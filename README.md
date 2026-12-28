# TEST-AP-DTF

Application web locale de préparation de photos pour impression DTF textile.

![Aperçu de l’application DTF](docs/apercu-application.png)

## Fonctionnalités

- Import de plusieurs images JPG, PNG ou WebP jusqu’à 50 Mo par image.
- Banque de visuels temporaire, sans modification des originaux.
- Sélection des visuels et nombre d’exemplaires par visuel.
- Placement automatique par rectangles à 300 DPI, sans redimensionnement.
- Largeur utile, espacement, marge extérieure et rotation à 90° configurables.
- Limites de 200 exemplaires et 100 mégapixels par planche.
- Aperçu du placement avec cadres et numéros de visualisation.
- Export TIFF à 300 DPI avec les canaux C, M, Y, K et un canal blanc.
- Consultation du canal blanc avant l’export.

## Installation

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

## Lancement

```bash
flask --app app run --host 127.0.0.1 --port 5000
```

Ouvrez ensuite [http://127.0.0.1:5000](http://127.0.0.1:5000). Le serveur est prévu pour un usage local ; les images sont stockées dans un répertoire temporaire supprimé à l’arrêt.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Export DTF

Le fichier exporté est un TIFF contigu à cinq canaux : CMJN plus canal blanc. Les zones transparentes ne reçoivent aucune encre CMJN. Le canal blanc correspond à la zone opaque des visuels. Aucun miroir n’est ajouté ; cette opération reste à effectuer dans le RIP.

Le profil CMJN embarqué est `CGATS001Compat-v2-micro.icc`, issu des Compact ICC Profiles de Photo Sauce et publié sous CC0. Le texte de licence est fourni dans `licenses/Compact-ICC-Profiles-CC0.txt`. La conversion RVB vers CMJN utilise Pillow ; pour une conversion colorimétrique certifiée, utilisez le profil fourni par votre RIP.
