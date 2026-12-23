# Vérifications manuelles avant publication

Les tests automatisés vérifient des fichiers locaux synthétiques, notamment la
conversion MP3 à tous les débits proposés et la fusion de pistes pour les
cinq résolutions proposées ; ils ne remplacent pas les vérifications
sur Windows et sur les plateformes réelles ci-dessous. Utiliser
uniquement des contenus autorisés et noter la date, les versions de yt-dlp et
FFmpeg, le système, le type de lien et le résultat. Ne pas publier de cookies,
liens privés ou jetons dans les journaux.

- [ ] Windows : vérifier le nom Boitier Media Downloader et la nouvelle icône
      dans l'installateur, le menu Démarrer, le raccourci Bureau facultatif,
      la fenêtre et la barre des tâches. Vérifier aussi une mise à jour depuis
      la version précédente : réglages, téléchargements et raccourcis conservés.
- [ ] Windows : démarrage, choix clair/sombre, redémarrage et mémorisation.
- [ ] Réglages : vérifier Enregistrer et Annuler pour Fichiers, Réseau et
      Alertes, puis redémarrer. Vérifier les limites et la conservation des
      réglages et destinations des tâches déjà en file.
- [ ] Alertes : essayer son actif/inactif et fenêtre active/inactive ; vérifier
      une seule alerte à la fin de la file, y compris en cas d'erreur ou
      d'annulation, sa fermeture automatique et le silence pendant l'attente.
- [ ] MP3 : tester 32, 96, 128 et 320 kb/s ; inspecter le fichier obtenu avec
      ffprobe. Vérifier aussi la lecture des fichiers finaux.
- [ ] Vidéo MKV et MP4 : tester les plafonds de 144p à 720p et contrôler le
      conteneur, la hauteur et les pistes avec ffprobe, y compris une source
      sans qualité admissible et une source déjà multiplexée. Vérifier que le
      format choisi est mémorisé et qu'un fichier existant est conservé.
- [ ] Tester « Réduire la vidéo » avec un site proposant seulement une source
      supérieure, contrôler la résolution et le son, l'espace temporaire, et
      vérifier l'échec ou l'annulation de conversion sans perte de la source.
- [ ] Tester un lien direct sans résolution connue, avec la case correspondante
      désactivée puis activée, et vérifier l'avertissement sur le plafond.
- [ ] Lien direct, YouTube, Odysee, Rumble et publication Telegram publique :
      analyser, télécharger, lire le résultat et vérifier les messages d'erreur.
- [ ] Tester un lien inaccessible, un dossier non inscriptible, FFmpeg absent,
      annulation, nouvelle tentative, playlist et fermeture en cours de travail.
- [ ] Vérifier les limites du mode turbo avec et sans aria2c, et les tâches
      simultanées jusqu'à 10 sur une connexion et des contenus autorisés.
- [ ] Vérifier les menus couper/copier/coller et le retrait de lignes échouées,
      sans suppression des fichiers ou des téléchargements actifs.
- [ ] Ajouter deux fois le même lien dans le même dossier, puis annuler une
      tâche en attente et une tâche en cours ; vérifier la file et le journal.
- [ ] Vérifier deux médias portant le même titre et la progression de la fusion.
- [ ] Télécharger deux fois un même MP3 au même débit : vérifier que le fichier
      final existant est conservé, puis retenter après un échec de conversion.
- [ ] Vérifier des liens incomplets ou mal formés et le redémarrage obligatoire
      après une mise à jour yt-dlp réussie.

La disponibilité dépend du contenu et des services ; ces cases ne sont pas
considérées comme validées tant qu'elles n'ont pas été testées réellement.

## Observation Rumble sur Windows (19 décembre 2026)

Sur Windows 10 avec yt-dlp 2026.12.12 et le profil Firefox, un essai
utilisateur sur une vidéo publique a affiché « Terminé » en MP3 96 kb/s et
avec un plafond vidéo de 720p, sans autoriser la résolution inconnue. Le même
lien a échoué au plafond 144p avec « Requested format is not available ».
L'utilisateur confirme que les deux fichiers se lisent très bien. Leurs
caractéristiques exactes n'ont pas été contrôlées avec ffprobe et la version
de FFmpeg n'a pas été relevée. Ces observations ne garantissent pas les
résultats pour d'autres liens ou réseaux.

## Essais utilisateur YouTube et Odysee sur Windows (19 décembre 2026)

L'utilisateur indique que des téléchargements et de nouveaux essais YouTube
et Odysee fonctionnent. La capture montre des tâches audio MP3 96 kb/s et
vidéo aux plafonds 144p et 360p marquées « Terminé ». Un MP3 YouTube déjà
présent a été signalé comme conservé et un doublon en cours a été refusé.
La capture ne suffit pas à attribuer chaque ligne à une plateforme ni à
vérifier avec ffprobe les débits, résolutions ou pistes des fichiers.

## Diagnostic réseau facultatif

Les liens de test publics utilisés dans `tests/test_sites_reels.py` proviennent
des exemples de yt-dlp. Le test analyse les pages **sans télécharger** les médias :
il ne prouve donc pas la conversion ou la lecture des fichiers. Il contacte les
quatre services, sans cookies ; leur disponibilité ou les restrictions réseau
peuvent provoquer des échecs. Pour le lancer sous Windows dans l'invite de
commandes, après installation :

```bat
set BOITIER_TEST_SITES=1
python -m unittest discover -s tests -p test_sites_reels.py -v
set BOITIER_TEST_SITES=
```

Pour valider les téléchargements réels, utiliser ensuite l'interface avec des
médias courts qu'on est autorisé à enregistrer, puis contrôler les fichiers.
L'exécution des tests réseau n'enregistre pas les liens de l'utilisateur.
Un workflow GitHub séparé, « Compatibilité sites (diagnostic) », exécute aussi
ce contrôle lors de modifications de ses fichiers ou à la demande une fois
le workflow disponible sur la branche par défaut. Comme ce contrôle dépend de
services tiers et de liens publics qui peuvent changer, un échec doit être
étudié : il ne démontre pas à lui seul un défaut de l'application.

Un second diagnostic distinct, `tests/test_telechargements_reels.py`, peut être
activé avec `BOITIER_TEST_TELECHARGEMENT=1`. Il essaie de télécharger quatre
secondes de deux publications publiques, en audio et vidéo, dans des dossiers
temporaires ; les fichiers sont supprimés après le test. Les limites réseau,
les tailles de flux ou les changements des sites peuvent faire échouer le test.
Le workflow GitHub « Téléchargements réels (diagnostic) » effectue ces essais
indépendamment des tests généraux. La résolution inconnue est autorisée pour ce
diagnostic : le plafond de 720p ne peut alors pas être garanti.
