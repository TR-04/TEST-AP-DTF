# TEST-AP-DTF

Application web locale de préparation de photos pour impression DTF textile.

![Aperçu de l’application DTF](docs/apercu-application.png)

## Fonctionnalités

- Import de photos JPG, PNG ou WebP jusqu’à 50 Mo par image, sans modifier les originaux.
- Préparation à 300 DPI avec largeur d’impression en centimètres et dimensions proportionnelles.
- Réglages de luminosité, contraste, saturation, netteté et éclaircissement des ombres.
- Retrait optionnel d’un fond uni et évitement d’une couleur de textile.
- Tramage avec préréglages Souple, Équilibré et Détails, ou réglages LPI, angle, intensité et taille minimale des points.
- Fondu des bords, anti-haze, décontamination du blanc et masque de protection des détails.
- Cinq vues de contrôle : sur textile, damier, zones retirées, avant/après et sous-couche blanche.
- Export PNG couleur transparent, PNG de couche blanche et planche de test Original / Plein / 25 / 30 / 35 LPI.
- Ajout des photos tramées à la banque de visuels de la session.
- Composeur de planches avec largeur, quantité, rotation et modes de blanc `none`, `full` ou `whites` par visuel.
- Placement automatique à 300 DPI, limité à 200 exemplaires et 100 mégapixels par planche.
- Export TIFF à 300 DPI avec les canaux C, M, Y, K et un canal blanc, avec profil ICC incorporé.

L’application reste prévue pour un usage local sur `127.0.0.1`. Les images sont stockées dans un répertoire temporaire supprimé à l’arrêt ; elle n’est pas exposée publiquement.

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

Ouvrez ensuite [http://127.0.0.1:5000](http://127.0.0.1:5000).

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Les tests couvrent le placement, le redimensionnement à 300 DPI, la suppression du fond, le tramage, la rétraction du blanc, les vues de contrôle, les exports PNG et le parcours complet jusqu’à la planche TIFF.

## Export DTF

Le fichier de planche exporté est un TIFF contigu à cinq canaux : CMJN plus canal blanc. Les zones transparentes ne reçoivent aucune encre CMJN. Le canal blanc correspond à la zone opaque des visuels, avec les modes et la rétraction configurés dans le composeur. Aucun miroir n’est ajouté ; cette opération reste à effectuer dans le RIP.

Les PNG de préparation sont exportés à 300 DPI. La convention de la couche blanche PNG est : noir = blanc imprimé, blanc = aucune encre blanche.

Le profil CMJN embarqué est `CGATS001Compat-v2-micro.icc`, issu des Compact ICC Profiles de Photo Sauce et publié sous CC0. Le texte de licence est fourni dans `licenses/Compact-ICC-Profiles-CC0.txt`. La conversion RVB vers CMJN utilise Pillow ; pour une conversion colorimétrique certifiée, utilisez le profil fourni par votre RIP.
