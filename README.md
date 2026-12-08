# AI Animation Studio — application complète

Application web de production vidéo par agents IA, conforme au cahier des charges.

| Couche | Technologie |
|---|---|
| Frontend | React 18 + TypeScript, Vite, Tailwind CSS, composants shadcn/ui (Radix), Framer Motion, React Router, Zustand, TanStack Query, SSE |
| Backend | FastAPI, SQLAlchemy 2, JWT, SSE temps réel |
| Agents | LangGraph : 11 agents producteurs + Quality Supervisor (score /100, 3 tentatives, validation humaine) |
| LLM des agents | Qwen2.5-7B via Ollama (gratuit, local) ; sans Ollama : logique heuristique à partir de votre texte |
| Base de données | SQLite par défaut, PostgreSQL via `DATABASE_URL` (docker compose fourni) |
| Génération média | **Local CPU** (illustrations animées + voix de synthèse + FFmpeg) ou **GPU Kaggle gratuit** (SDXL-Turbo, Wan 2.1/2.2, Piper) |
| Montage | FFmpeg : sous-titres, ducking de la musique, MP4 H.264 + AAC, WAV 48 kHz / 24 bits |

## Démarrage
```
./lancer.sh        # Mac/Linux      (Windows : lancer.bat)
```
Ouvrez http://localhost:8000, créez un compte, puis « Créer une vidéo ». L'interface est déjà compilée (`frontend/dist`).
Développement : `cd frontend && npm install && npm run dev` (proxy vers le backend sur :8000).
Docker : `cp .env.example .env && docker compose up --build`.

## GPU gratuit Kaggle
1. Clé API : kaggle.com → Settings → API → *Create New Token* → `~/.kaggle/kaggle.json`. Compte validé par téléphone (GPU + Internet).
2. Page **Paramètres** : moteur « GPU Kaggle », votre identifiant, modèles. « Tester les connexions ».
3. Chaque lot (images, clips, voix) est envoyé comme dataset privé, `kaggle/aias_gpu_worker.ipynb` le traite sur GPU, les fichiers reviennent dans `storage/projects/<id>/`. Le journal du projet affiche l'état Kaggle.

## Journaux (pour se repérer et corriger)
- `storage/logs/app.log` : JSON par ligne, avec `req` (identifiant de requête), `project`, `agent`, `stage`, `attempt`, `score`, `ms`, et la pile d'appels des erreurs.
- Chaque réponse d'erreur de l'API contient `request_id` ; l'interface l'affiche (« réf. xxxx ») : `grep xxxx storage/logs/app.log`.
- Les erreurs JavaScript du navigateur sont envoyées au même fichier (logger `frontend`).
- Le **journal du projet** (onglet Studio → Journal, page Agents IA) montre chaque agent, chaque contrôle du superviseur (OUI / PARTIEL / NON) et les erreurs ffmpeg complètes.
- Variable `AIAS_FAULT=video:1` : injecte une panne pour tester la boucle de correction.

## Tests
```
cd backend && python -m pytest tests -q        # API, pipeline complet, 3 échecs -> validation humaine, backend Kaggle simulé
```
Les tests d'interface (Playwright) parcourent : inscription → création → validation du scénario → agents en direct → studio → montage/réordonnancement → livraison → téléchargement → bibliothèque → paramètres → mobile.

## Ce qui est vérifié, et ce qui ne l'est pas
- Vérifié automatiquement : tout le pipeline en mode local (MP4 valide, WAV 48 kHz / 24 bits, sous-titres, boucle de correction, validation humaine), l'orchestration Kaggle avec un client simulé, l'interface complète.
- **Non vérifié ici** : l'exécution réelle de `aias_gpu_worker.ipynb` sur un GPU Kaggle (diffusers/Wan/Piper), Ollama, PostgreSQL et Docker. Au premier essai, lisez le journal du projet : une erreur de version ou de mémoire GPU y apparaît avec la fin du journal Kaggle.
- Le moteur local produit des illustrations simples et des voix de synthèse robotiques : c'est un mode de secours/développement. La qualité visuelle et vocale attendue vient du moteur GPU (Wan, SDXL, Piper) et sera moindre que votre vidéo exemple.
- Le contrôle de cohérence des personnages est exact en mode local (couleurs de référence) et seulement approximatif (« PARTIEL ») sur GPU.

## Pipeline GPU v3 (Kaggle)
- Style choisi par l'utilisateur à la création : 3D stylisé, 2D net, photoréaliste (+ anime, cartoon, pixel).
- Chaque plan : image clé générée par le pipeline (SDXL-Turbo + IP-Adapter facultatif) → Wan 2.2 TI2V-5B image→vidéo (repli Wan 2.1 1.3B) → RIFE (→30 i/s) → Real-ESRGAN (480p→720p) → synchro labiale Wav2Lip (expérimentale).
- Voix : XTTS-v2 (émotions via vitesse/température) avec repli Piper, exportées en WAV 48 kHz / 24 bits.
- Plans de 3 à 5 s, verbes d'action et mouvement de caméra (suivi du personnage) dans les prompts.
- Les étapes GPU n'ont pas pu être testées sans GPU : consultez les journaux du notebook (repli utilisé indiqué).

## Vérifier la chaîne Kaggle automatiquement
Paramètres → moteur Kaggle → Enregistrer → **Tester la chaîne GPU Kaggle**. L'application crée un dataset, lance le notebook (GPU + internet activés), puis affiche le GPU obtenu et l'état de chaque modèle/outil (Wan, SDXL/FLUX, XTTS, Piper, Wav2Lip, RIFE, Real-ESRGAN, FFmpeg). Pré-requis Kaggle : compte vérifié par téléphone (nécessaire pour activer GPU et internet dans les notebooks).

## Gestion automatique de Kaggle
- **Un seul lot à la fois** (verrou) : l'application n'occupe jamais plus d'une session GPU (Kaggle en autorise 2).
- **Nettoyage avant chaque lot** : les anciens notebooks/datasets `aias-*` terminés ou orphelins sont supprimés (`kaggle kernels/datasets delete`) ; ceux encore actifs sont attendus (25 min max).
- **Nettoyage après chaque lot** : dataset et notebook du lot sont supprimés, réussite ou échec.
- **Vérification du résultat** : le notebook écrit un `manifest.json` (identifiant du lot + éléments) ; l'application refuse tout résultat d'un autre lot ou incomplet.
- **Nouveaux essais automatiques** (3 max) pour les pannes d'infrastructure ; pas de nouvel essai si le notebook lui-même est en erreur (le journal Kaggle est affiché).

## Auto-réparation et escalade humaine
- **Prévention** : avant chaque agent, les données stockées sont normalisées (émotions inconnues du LLM comme « angoisse » → peur, etc.).
- **Erreur simple** (KeyError, ValueError… + une réparation a changé les données) : réparation puis nouvelle exécution immédiate, sans consommer d'essai.
- **Erreur complexe** (donnée d'une étape précédente absente, même erreur deux fois de suite) : validation humaine tout de suite, sans gaspiller de GPU.
- **Notebook Kaggle en erreur** : la vraie trace revient dans `manifest.json` ; une table de corrections automatiques (mémoire GPU → mode économe, IP-Adapter → texte seul, XTTS → Piper, RIFE/ESRGAN → FFmpeg, Wan → 1.3B) relance le lot.
- **Repli sans blocage** : images clés → images du storyboard ; clip GPU impossible → image animée par zoom (signalée comme « plan de secours ») ; plan manquant au montage → idem.
- **Diagnostic** : Paramètres → « Télécharger le diagnostic » produit un fichier unique (réglages sans secrets, erreurs du projet, extraits du journal) à envoyer pour le support.

## Économiser les 30 h GPU gratuites de Kaggle
- **Le GPU ne tourne que pendant un lot** : un notebook = un lot, il s'arrête dès la fin ; le lot est supprimé du compte juste après. Annulation d'un projet, arrêt de l'application ou bouton « Arrêter tout sur Kaggle » : tous les lots AIAS sont supprimés. Garde-fou : le notebook se coupe seul après sa durée maximale.
- **Cache des résultats** (`storage/gpu_cache`) : un plan, une image ou une voix déjà générés avec les mêmes paramètres (texte, graine, taille, modèles, images/audio liés) ne repartent jamais sur le GPU. Si tout est en cache : aucun lot, 0 h consommée. Les résultats dégradés (repli) ne sont pas mis en cache.
- **Mode éco** (réglage, activé par défaut) : décors et storyboard sont dessinés en local ; le GPU ne sert qu'aux personnages, aux voix et à la vidéo.
- **Compteur et plafond** : heures GPU consommées sur 7 jours glissants affichées dans Paramètres ; au-delà du plafond (30 h par défaut), plus aucun lot n'est envoyé. C'est une estimation : le compteur officiel est sur kaggle.com.
- Le notebook n'installe que les paquets nécessaires au lot ; pas de nouvel essai identique après une erreur du notebook.
- Pensez à valider le scénario avant de lancer : chaque régénération des plans inchangés est gratuite grâce au cache, mais changer un prompt relance ce plan.

## Dataset Kaggle : fichiers à plat
Le client Kaggle n'envoie pas les sous-dossiers d'un dataset. Toutes les images/audio de référence sont donc copiées à la racine du dataset (`f<hash>_nom.ext`). Le faux client des tests reproduit cette règle : un chemin en sous-dossier fait échouer le lot comme sur le vrai Kaggle. Une erreur « fichier manquant » n'est jamais « réparée » par un réglage automatique (c'est un bug) et ne relance pas de GPU.

## Mise en scène (référence : plan d'ensemble → gros plans sur celui qui parle)
- 1er plan d'une scène = plan d'ensemble (tous les personnages) ; ensuite UN SEUL personnage à l'image, celui qui parle ; deux interlocuteurs dans un même plan = plan à deux.
- Plan d'un seul personnage : son visage est fixé par son image de référence (IP-Adapter). Plan à deux : texte seul (sinon les deux prennent le même visage).
- Gestes et mouvements de caméra tournent d'un plan à l'autre (pas de mains jointes partout), négatifs anti-clones, même graine par scène pour un décor cohérent.
- Style « 2D net » = illustration peinte à lumière chaude, proche de la vidéo de référence.

## Respect strict du script (v8)
- **Lieu exact** : le lieu cité dans la demande (gare, café, aéroport, parc, école…) devient le décor, avec une description visuelle précise (`setting_en`) envoyée aux images et à Wan. Le Script Doctor *corrige* le scénario si le LLM l'a remplacé par un autre décor ; le superviseur bloque s'il manque.
- **Actions jouées** : chaque verbe de la demande (se rencontrer, saluer, danser, manger, courir, pleurer, s'asseoir…) est attribué à une scène, puis à un plan, et écrit dans le prompt (« Action (must be clearly performed) »). Chaque réplique porte un `action_en` (ce que le personnage fait en parlant). Une action à deux (poignée de main, étreinte) montre les deux personnages dans le même plan.
- **Émotions** : le visage ET le corps (posture, mains, épaules) sont décrits selon l'émotion de la réplique.
- **Styles au choix** : 3D stylisé, 2D net, 2D peint, anime, cartoon, pixel, photoréaliste (Créer → Style graphique).
- Limite : ces règles dirigent le modèle, elles ne le forcent pas. Wan peut encore rater un geste ; regardez les images clés avant de lancer les clips.

## Synchro labiale pilotée par la voix (v9)
- La piste audio donnée à Wav2Lip est **celle du montage** (0,25 s de silence, répliques espacées de 0,2 s, même durée que le plan) : la bouche suit la voix au bon instant. La durée du clip Wan est alignée sur celle du montage (plus de dernière image figée).
- Seuls les plans **à un seul personnage qui parle** sont synchronisés (sinon Wav2Lip synchroniserait le mauvais visage). Les images clés de ces plans demandent un visage de face, bien visible.
- Wav2Lip ne plante plus si une image n'a pas de visage détecté : il réutilise la dernière position connue.
- Le journal indique pour **chaque plan** : « synchro labiale Wav2Lip appliquée » ou « NON appliquée — raison ». Si une panne d'installation arrive, elle n'est pas retentée sur chaque plan (économie de GPU).
- Montage final à 30 i/s (clips interpolés RIFE) au lieu de 25.
- Limite : Wav2Lip détecte mal les visages très stylisés ; en 2D peint ou pixel art, attendez-vous à « visage non détecté ».

## Vérification complète (v10)
- Contrôles : analyse statique (aucun nom indéfini), compilation, TypeScript, 37 tests dont un rendu complet sur faux Kaggle dont la vidéo finale est mesurée (30 i/s, durée image = durée son = durée du montage).
- Corrigé : émotion demandée jouée dans la bonne scène ; un événement unique (rencontre, poignée de main) n'est plus répété ; deux personnages n'ont jamais le même haut ni les mêmes cheveux ; clip Wan trop court = léger ralenti (≤ x1,35) au lieu d'une image figée ; crash `KeyError: 'pleurs'` du scénario de secours.

## Vraies animations : Wan rapide + garde-fous (v11)
Cause des « zooms » observés : Wan 2.2 plantait en mémoire GPU (« CUDA out of memory ») sur tous les plans, et le secours « zoom sur l'image » était validé en silence.
- **Modèle par défaut : FastWan 2.2 TI2V-5B** (4 étapes, sans guidance) au lieu de Wan standard (30 étapes × 2 passes) : environ 15× moins de calcul. Les anciens réglages sont migrés automatiquement au démarrage. Wan standard reste choisissable (Paramètres).
- **Mémoire** : taille de la vidéo calculée d'après un budget de jetons (≈ 672×384 pour 4 s), VAE en tuiles, fragmentation réduite, float16 sur T4/P100 (le bfloat16 y est émulé donc très lent). Après un « out of memory » : libération complète, rechargement du modèle si besoin, puis 3 essais de plus en plus petits ; la taille qui marche est gardée pour les plans suivants. Images noires/NaN en float16 → nouvel essai en bfloat16.
- **Plus de zoom silencieux** : un plan que Wan n'a pas pu animer est signalé (`DÉGRADÉ`), l'application relance **uniquement ces plans** avec moins de mémoire, et le superviseur **refuse** la vidéo tant qu'il reste un zoom (3 tentatives, puis validation humaine).
- **Images clés** : SDXL 1.0 complet (consignes négatives actives, tailles natives, IP-Adapter avec le bon encodeur ViT-H) au lieu de SDXL Turbo, qui ignorait les consignes anti-visages-déformés.
- Le journal indique pour chaque plan : `animé par Wan (672x384, 97 images, 4 étapes) en N s`.
- Non vérifié sur un vrai GPU : durée réelle par plan sur T4 (estimation : 1,5 à 4 min), qualité des mouvements. Premier lot : téléchargement du modèle (≈ 20 Go) compté dans le temps GPU.

## v12 : correctif mémoire Wan, arrêt réel, LLM suspendu
Journal du 15/11 : sur T4, Wan a encore dépassé la mémoire GPU (même à 512×288 / 61 images : ce n'étaient donc pas les activations mais les poids qui remplissaient le GPU), 46 min gâchées, puis un nouvel essai lancé *après* ton clic « Arrêter Kaggle ».
- **Chargement en 2 étapes** : (A) l'encodeur de texte (≈ 11 Go) tourne seul puis est supprimé ; (B) le modèle vidéo est chargé seul, poids en **fp8** (≈ 5 Go au lieu de ≈ 10 Go), calcul en fp16. Il reste ≈ 9 Go pour le calcul. Si l'étape A est impossible (version de diffusers), repli sur l'ancien chargement, signalé dans le journal.
- **Échec rapide** : si le premier plan échoue après ses 3 essais, le lot s'arrête aussitôt (≈ 5 min perdues au lieu de 46) et la correction automatique (`low_vram`) repart.
- **Arrêter Kaggle = arrêt réel** : les générations en cours sont annulées et aucun nouvel essai n'est lancé derrière.
- **LLM suspendu 30 min après un délai dépassé** : le Story Writer expirait (10 min), puis le Script Doctor expirait encore (10 min). Désormais le 2e agent bascule immédiatement en scénario de secours. Un modèle Ollama plus léger (ou « LLM activé » décoché dans Paramètres) évite complètement l'attente.
- **Diagnostic dans le journal** : carte GPU, mémoire après chargement, précision, fp8, erreur complète du notebook (même quand le lot échoue).

## v13 — correctifs issus des journaux v12
- Noms de fichiers envoyés à Kaggle en ASCII (le « Sébastien.png » faisait échouer tout le lot d'images clés).
- Image de référence manquante : non fatal (image générée sans fixer le visage, note au journal).
- Images clés : 2 essais, puis arrêt net — plus de repli silencieux sur les dessins du storyboard (économise ~1 h de GPU).
- Post-traitement : RIFE/Real-ESRGAN (Vulkan, indisponible sur Kaggle) abandonnés dès le premier échec ; repli FFmpeg direct.

## v13b
- Noms propres de la demande : le Script Doctor les impose (personnage générique renommé, lieu ajouté) ; le contrôle devient bloquant s'ils manquent encore après correction.
- Barre de progression Wan : estimation recalée (5 min + 6,5 min/plan) et asymptotique ; message au journal si le lot dépasse l'estimation.

## v14 — qualité plan par plan
- **Un seul exemplaire par personne** : prompts « exactly N people », négatifs anti-collage/planche de personnages/doublons ; chaque image clé est contrôlée sur le GPU (comptage de visages) et refaite avec une autre graine (3 essais) avant de lancer Wan.
- **Membres complets** : consignes « deux bras, deux mains, cinq doigts, tout le corps visible » + négatifs (membres manquants, mains fusionnées…). Le contrôle automatique ne détecte pas les membres manquants : à vérifier à l'œil.
- **Caméra fixe** : plus aucun zoom/travelling/panoramique dans les prompts ; contrôle de décalage global de l'image.
- **Chaque plan est validé avant le suivant**, dans le même notebook (modèle déjà chargé : pas de rechargement) : doublons de visages, plan quasi figé, caméra qui bouge → seul ce plan est refait (2 essais, budget 4 reprises par lot). Les plans encore non conformes sont signalés, non mis en cache ; « Régénérer » ne refait que ceux-là (graine différente), les autres viennent du cache GPU.
- **Continuité** : la scène n+1 prolonge la scène n (personnage commun imposé, phrase de raccord dans les prompts) ; contrôle superviseur.
- **Sous-titres propres** : toute phrase d'instruction (« Voici le scénario… », plans, caméra) est retirée des dialogues, donc de la voix et des sous-titres ; contrôle superviseur bloquant.
- **Base de données** : à la fin, seule la vidéo finale est conservée (assets et fichiers intermédiaires supprimés). « Régénérer »/réordonner un projet nettoyé repart des personnages ; les résultats Kaggle restent en cache.

## v14b
- Nombre de plans : ~1 plan par 5 s et par scène (avant : au moins 1 plan par réplique, jusqu'à 3 plans/scène → 9 clips pour 3 scènes/20 s). Un plan coûte ≈ 6 min de GPU quelle que soit sa durée.

## v15 — Scene Continuity Supervisor + audit des agents
- **Scene Continuity Supervisor** (`backend/app/agents/continuity.py`), 2 passes, tous les contrôles en local (0 h de GPU) :
  - passe 1 après les clips : ordre/doublons, dialogues complets (aucune réplique perdue ni répétée au raccord), parole qui tient dans le plan, dérive du personnage/décor dans le plan, raccord visuel entre plans d'une même scène ; score par séquence et par raccord (pondérations 25/25/20/15/10/5). ≥95 validé ; 80–94 correction locale gratuite (fondu plus long au raccord) ; <80 et cause = animation → régénération ciblée de CES séquences seulement.
  - passe 2 après le montage : séquences présentes sans doublon, dialogue ni perdu ni répété ni coupé, images figées longues, noirs parasites, raccords faibles. Les erreurs critiques bloquent la validation.
- **Économie des heures Kaggle** : 1 seule correction GPU par génération (tentatives suivantes sans GPU), 2 séquences max en un seul lot, plafond 25 min de GPU de correction, refus si le quota hebdomadaire ne le permet pas (sinon « Régénérer » refait seulement ces plans), meilleure des deux versions conservée, estimation GPU affichée avant chaque lot.
- **Audit de chaque agent** : Director = caméra fixe (plus de zoom/travelling/épaule) ; Storyboard = actions de la demande réparties dans l'ordre, une fois chacune ; Script Doctor = narration retirée si les dialogues dépassent la durée demandée (22,9 s pour 20 s demandées au lieu de 33,8 s) ; scénario de secours (sans LLM) = émotion tirée de la demande, jamais deux fois la même réplique.
- Les mesures visuelles du superviseur sont des heuristiques (histogrammes de couleur) : elles détectent un changement franc de personnage/décor, pas un visage légèrement différent.

## v16
- **Découpage des longues répliques** : coupées aux phrases (puis virgules), aucun mot perdu ; jamais plus de ~5 s de parole par plan, plus de plans si besoin (fini l'image figée sur un long dialogue).
- **Silences artificiels** : début/fin de chaque voix rognés (jamais au milieu d'une phrase).
- **Passe finale du Scene Continuity Supervisor** : + personnages/décor stables dans chaque séquence et transitions naturelles (pas de coupure brutale dans une même scène) mesurés sur la vidéo assemblée.
- **Script Doctor** : marge de 30 % pour les pauses (narration retirée dès que la parole dépasse 70 % de la durée demandée).

## v17 — identité, décor unique, caméra stable, texte prononcé intact

- **Références de personnages** : une seule vue (portrait trois quarts, fond uni gris), plus de « fiche personnage » ; force IP-Adapter ramenée à **0,35**. Le notebook refuse une image clé trop proche de sa référence (copie) ou à fond uni (aucun décor) et la refait avec une autre graine (3 essais, sinon signalée).
- **Identité** : chaque personnage a un **genre** (champ `gender`, sinon déduit de la description, des pronoms de la demande ou du prénom) et une **tenue fixe** (`outfit_en` + cheveux) répétées dans chaque prompt (« Outfits never change… »).
- **Caméra** : consigne écrite en positif (« le sujet reste à la même distance de la caméra… ») car FastWan ignore les négatifs ; le notebook mesure la taille du visage début/fin de clip et **refait seul** le plan où le sujet grossit (> ×1,3).
- **Images clés** : négatifs ajoutés (texte, signature, watermark, logo).
- **Script Doctor** : plus aucune troncature ni « … » dans le texte prononcé : phrases/propositions entières retirées (`shorten_text`).
- **Plans** : scènes parlées en plans moyens / rapprochés / gros plans (visages grands).
- **Lieu unique** : si la demande ne cite qu'un lieu, toutes les scènes et tous les plans partagent le même décor, la même heure et le même paysage ; seul l'angle change (`unify_location`).
- **Agrandissement** : Real-ESRGAN x2 en PyTorch (spandrel, sans Vulkan), repli Lanczos ; sauté si la vidéo a déjà la taille finale.
- Non testé sur GPU (aucun GPU ici) : lancez une vidéo de ≤ 3 plans et regardez le journal (« image clé refusée », « se rapproche de la caméra »).

### v17b — corrections après le premier test
- « banc en **bois** » n'est plus pris pour une forêt (la règle du lieu unique s'applique) ; « Scène 1 » n'est plus pris pour un personnage ; « br**un**s » ne déclenche plus l'action « courir », « sou**rit** » non plus.
- Une demande écrite en blocs « Scène 1 : … » devient une scène par bloc ; le texte avant « Scène 1 » est la description générale (personnages, lieu), pas une scène. Chaque action est jouée dans SA scène.
- Ce que vous écrivez d'un personnage (âge, genre, cheveux, pull, pantalon) est utilisé tel quel dans tous les prompts.
- Plan à deux personnages : l'un à gauche, l'autre à droite, et la référence de chacun n'agit que sur sa moitié de l'image (masques IP-Adapter) ; avant, ces plans étaient en texte seul, donc visages différents. Force d'identité d'un seul personnage : 0,5 (0,35 ne gardait pas assez le visage).

### v17c — d'après le journal du premier test
- Arrêt demandé par l'utilisateur pendant les clips : le workflow s'arrête (plus de clips de secours en zoom ni de contrôle de continuité après l'arrêt).
- Prompt d'image clé raccourci (le journal montrait « truncated … 77 tokens ») : fiche courte par personnage (nom, genre, cheveux, haut, bas) toujours entière, décor et type de plan avant le style.
- « sourire » ne déclenche plus l'action « rire aux éclats ».

### v17e
- Kaggle annule parfois le notebook de lui-même (statut CANCEL_ACKNOWLEDGED, sans votre arrêt) : un nouvel essai automatique est lancé au lieu de fabriquer des clips de secours en zoom. Le message d'erreur n'affiche plus de morceaux de journal illisibles.
- « bureau en verre » n'est plus pris pour une action « boire ».

## v18 — LLM rapide, décor/vêtements/actions fidèles, 2 GPU Kaggle

- **LLM (Ollama)** : réponse en flux avec délai TOTAL par appel (plus de 600 s dans le vide), modèle choisi parmi ceux réellement installés (défaut `qwen2.5:3b`), contexte réduit, suspension 10 min après un dépassement. Le Script Doctor n'appelle plus le LLM (règles déterministes).
- **Demande détaillée** (« Scène 1 : … » ou ≥ 90 mots) : la structure (lieu, personnages, actions, tenues) vient de VOTRE texte ; le LLM n'écrit que les répliques (court), chaque réplique est vérifiée (pas de consigne de scène, pas de narration), sinon la réplique déduite de ce que fait le personnage dans votre texte est gardée. Sans LLM : mêmes répliques déduites du texte, jamais de phrase hors sujet ni de doublon.
- **Actions par personnage** (« Karim l'écoute, les bras croisés » = Karim), plan final à deux quand la scène est à deux.
- **Décor écrit par vous** (bureau en verre, fenêtres, plantes, étagères blanches…) répété dans tous les plans du lieu.
- **Vêtements** : le notebook vérifie la couleur du haut sur chaque image clé (refait sinon) ; vestes/cardigans… interdits dans les négatifs si la tenue n'en a pas.
- **Fondus** seulement entre scènes (plus de fondu au noir au milieu d'une scène).
- **2 GPU Kaggle (T4 x2)** : la moitié des plans part sur le 2e GPU en parallèle (réglage `kaggle_dual_gpu`, actif par défaut). Le quota Kaggle compte la durée de session : environ moitié moins d'heures pour les images et les clips. Repli automatique : si le 2e GPU échoue, ses plans sont refaits sur le principal ; si la mémoire machine est saturée (« Killed »), l'application repasse seule en 1 GPU.

## v18e — temps de calcul
Double GPU, interpolation (RIFE/minterpolate) et agrandissement (Real-ESRGAN) sont désactivés par défaut : ils multipliaient par 3 le temps d'un lot de clips (≈ 8 min par clip au lieu de ≈ 2). Ils restent activables dans Paramètres. Les anciens réglages à « 1 » sont remis à « 0 » une seule fois (settings_version 3).

## v18f — scénario écrit
Un texte déjà écrit (titres « SCÈNE n – titre (0:00 – 0:20) », « **PLAN n :** », « **NOM :** réplique », liste « Personnages principaux ») est repris tel quel : scènes, plans (un plan écrit = un plan filmé), répliques mot pour mot, personnages (âge, teint, cheveux, tenue, accessoires), décor, durée d'après les horaires. Aucun LLM n'écrit l'histoire ; il ne sert qu'à traduire les plans en anglais pour l'image (règles de secours sinon). Le nombre de clips = le nombre de plans : prévoir ≈ 2 min de GPU par clip.

## v18g — un seul GPU
Décision utilisateur : l'application tourne toujours sur UN seul GPU Kaggle (`kaggle.DUAL_GPU = False`). Le réglage « Double GPU » est ignoré (le 2e processus attendait jusqu'à ~10 min par lot sans rien rendre sur ce compte).

## v18h — LLM distant gratuit + agents qui travaillent ensemble
- **Paramètres → LLM distant gratuit** : Google AI Studio (Gemini, conseillé), Groq ou OpenRouter + clé gratuite. Ordre des agents texte : distant → Ollama → règles. Quota atteint / clé refusée / panne : repli automatique (suspension 3 min / 1 h / 1 min). La clé n'est jamais renvoyée en clair.
- **Bible de production** (`agents/bible.py`) : personnages (apparence figée), décor, règles, résumés de scènes, injectés dans chaque appel LLM ; `handoff` vérifie ce que l'agent précédent a livré (personnages déclarés, lieux) avant chaque agent.
- Agents texte branchés : Story Writer (histoire/répliques/traduction des plans), Script Doctor (relecture + répliques), Storyboard Artist (actions de plan, avec LLM distant seulement). Agents GPU inchangés.
- GPU : SDXL en DPM++ 2M Karras 22 étapes (au lieu d'Euler 28) = ~20 % de temps en moins sur images clés/personnages (`fast_sampler` dans les options pour revenir en arrière).

## v18j — genre, voix, plans à deux, file Kaggle
- **Genre** : champ `gender` sur chaque personnage. Lu dans le scénario, sinon déduit du prénom ; inconnu = vide (avertissement dans le journal, plus « homme » par défaut — c'était la cause de Léa dessinée en homme). Modifiable dans le Studio (onglet Scénario). Il sert aux prompts image (négatifs du genre opposé sur la fiche et les plans à une personne) et à la voix.
- **Fiches** : tenue (« pull vert foncé et jean »), cheveux (« mi-longs attachés »), boucle d'oreille, visage, barbe lus dans le scénario.
- **Voix** : choisies par genre ; deux personnages du même genre = deux voix et deux hauteurs ; hauteur ajustée après Kaggle (ffmpeg local). Réglage « Moteur de voix » : automatique = Piper pour le français, XTTS sinon.
- **Plans** : « en face d'elle », « les deux » → les deux personnages dans le plan ; plan parlé seul jamais en plan moyen/ensemble (visage entier) ; négatifs « tête coupée ».
- **Sous-titres** : coupés à la fin de la voix (+0,08 s).
- **File Kaggle** : le délai ne court qu'une fois le notebook RUNNING ; attente maximale 120 min (`AIAS_QUEUE_MAX_MIN`), puis arrêt sans nouvel envoi.
- **Non fait** : décor imposé par image de référence (nécessite un second IP-Adapter, non testable ici).

## v18k — validation des images clés, décor imposé, visages
- **Validation des images clés** (Paramètres → « Valider les images clés », activé par défaut) : après les images clés, la production s'arrête avant les clips. Dans le Studio, **cliquez sur une image mal faite** (décor non respecté, visage manquant…) puis « Refaire les images refusées », ou « Refaire seule » sur la carte : seule cette image est régénérée (autre graine), les autres viennent du cache, aucune heure GPU perdue. « Valider et lancer les clips » continue.
- **Clips plus calmes** : prompts de 80-120 mots, limites de mouvement écrites en positif (pas de grands gestes, caméra fixe, personne n'entre ni ne sort).
- **Décor** : l'image de décor vide du lieu (Environment Designer) sert de point de départ (img2img, force 0,72, recadrée selon le plan) des images clés. Repli automatique sur le texte seul.
- **Visages** (notebook, non testé sur GPU ici) : adaptateur IP-Adapter « visage seul » avec repli classique ; contrôle « visage manquant » sur les plans à deux ; détection de coupure interne dans un clip (tronqué si tardive, refait si précoce) ; Wav2Lip seulement si un visage assez grand est détecté ; restauration GFPGAN avant le montage (protégée par try/except).
- **Contrôle du scénario** : les actions difficiles (entrer, s'asseoir, prendre la main, rire ensemble) sont signalées au journal avec une suggestion de découpage.
- **Score honnête** : « Action conforme au scénario » n'est plus validée quand un plan est signalé.
- Réglages : `validate_keyframes`, `decor_ref`, `face_adapter`, `face_restore`, `clip_detail`, `clip_max_s` (0 = désactivé, non vérifié). Cache GPU v6 (les anciens résultats ne sont pas réutilisés).

## v18l — bouche, entrées, netteté, restauration complète
- **Bouche après la voix** : prompt « la bouche se ferme et reste fermée » ; synchro labiale Wav2Lip avec la boîte du visage fournie (le détecteur de Wav2Lip ne voit pas les dessins) sur gros plans, rapprochés et moyens ; sinon l'animation est arrêtée à l'instant le plus calme près de la fin de la voix et l'image est tenue (la durée du plan est conservée).
- **Détecteur de visages** : cascades classiques + visage de dessin animé, fusionnées. Un visage « manquant » n'est plus refusé trois fois : simple avertissement dans la galerie (bord d'alerte).
- **Entrées/sorties** : la consigne « personne n'entre » est levée pour un plan qui contient une entrée ; une porte visible est ajoutée au décor ; l'image clé montre la personne dans l'encadrement.
- **Style** : style court placé EN PREMIER dans le prompt d'image clé (la fin du prompt était coupée par CLIP) ; avertissement si le style d'une image clé s'écarte de la fiche personnage.
- **Restauration complète avant le montage** (Paramètres → « Restauration complète ») : image entière (visages, corps, décor, figurants) agrandie par Real-ESRGAN puis réduite à la résolution finale, puis restauration des visages GFPGAN (installation réparée). Netteté douce au montage.
- **Coupures** : seuil moins sensible, un seul nouvel essai quand la coupure est le seul défaut.
- **Scores** : les plans signalés par le contrôle GPU ne comptent plus comme « stables » ; estimation GPU des clips réaliste (≈ 8 à 14 min par plan).
- Avertissements du scénario affichés dans la galerie de validation. Cache GPU v7, réglages v6.
- Non testé sur GPU ici : le notebook (détecteurs, Wav2Lip avec boîte, restauration, GFPGAN) ; chaque étape a un repli et note sa raison dans le journal.

## v18m — corrections issues du journal du 3-4 décembre
- **Un seul sujet par plan** : « Gros plan sur Marc. Il regarde Léa » ne place plus Léa dans le cadre (avant : plan à deux, buste sans tête, ralenti).
- **Décor** : un lieu écrit « à ciel ouvert / terrasse / plein air / extérieur » produit un décor extérieur (négatifs : intérieur, plafond, comptoir, machine à café). Dans la galerie de validation, cliquez sur un décor qui ne convient pas puis « Refaire N décor(s) » : seul ce décor est refait, puis les images clés qui l'utilisent.
- **Synchro labiale** : tentative aussi sur un plan à un personnage même si le cadrage est mal étiqueté ; le motif de refus est détaillé dans le journal (cadrage, nombre de personnages, visage détecté ou non).
- **Restauration des visages** : plus de basicsr (son installation plantait) ; modèle GFPGAN chargé par spandrel + alignement facexlib. Si le détecteur ne voit aucun visage de dessin, le plan est laissé tel quel et le journal l'indique. Non testé sur GPU.
- **Première image parasite** : retirée du clip (au lieu de refaire le plan, ≈ 13 min GPU). Pas de ralenti sur un plan parlé : la dernière image est tenue.
- **Répliques longues** : un plan parlé n'est plus ralenti (×1,35) quand le clip est plus court que le plan : la dernière image est tenue après la voix.
- **Ancien lot Kaggle encore actif** : attente jusqu'à 90 min (avant 25) avant d'abandonner en plans de secours.

## v18o — corrections après le test « Tagne »
- **Restauration des visages** : le modèle GFPGAN renvoyait un tuple et attendait [-1, 1] (bug v18m : jamais appliquée). Corrigé ; si facexlib ne trouve pas de visage de dessin animé, le détecteur de dessin du notebook recadre et restaure. Un échec **signale le plan** (galerie + résultat) et pénalise le score.
- **Plans coupés à la voix** : la durée d'un plan suit sa réplique (voix + 0,25 s + 0,45 s, minimum 1,8 s) et peut être plus courte que dans le script ; le notebook coupe (plus de gel) ; le montage suit la durée réelle du clip.
- **Le héros n'est plus dans chaque plan** : après deux plans de suite sur le même personnage seul, le suivant montre l'interlocuteur (réaction) ou le décor vide ; la voix continue hors champ ; aucune référence de visage sur un plan sans personnage. Le prompt du Story Writer le demande aussi.
- **Métadonnées de plan** (cadrage, nombre de personnages) transmises au notebook pour les clips ; **montage toujours en 720p**.
- **Score honnête** : plan faible (visage non restauré, régénération échouée, séquence < 75) → pas de « VALIDÉ », validation humaine sans relance GPU automatique ; pénalité de 5 points par plan faible (max 25) sur le score final.
- **Style 2D/3D partout** : le style choisi est écrit en premier dans les prompts de décor, d'image clé et de clip, avec le style opposé en négatif (décors, véhicules, objets).
- **Contrôleur de style (v18o)** : le notebook compare le nombre de teintes et les dégradés de chaque image clé à la médiane du film (une image « photo » parmi des images 3D/2D est signalée dans la galerie avant les clips) et compare chaque clip à son image clé (dérive de style signalée, plan marqué faible).
