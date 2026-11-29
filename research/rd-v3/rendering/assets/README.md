# Material sample rights and registration

Poly Haven provides the four source textures under CC0. The editor serves local, resized derivatives of the 1K diffuse, OpenGL normal and packed ambient occlusion/roughness/metalness JPEG files. The asset manifest records publication date, authors, original byte hash, derivative byte hash, reported physical repeat dimensions and upstream file URL for every map. It uses identity placement because these swatches have no surveyed location. The adapter maps their repeats in metres onto planar UVs. The local source files total approximately 1 MiB. [Terms](https://polyhaven.com/license) · [Per-file receipts](sources.json) · [Exchange manifest](manifest.json)

| Used for | Source | Reported repeat |
|---|---|---|
| Cedar finish study | [Wood Floor Deck](https://polyhaven.com/a/wood_floor_deck) | 1.80 × 1.80 m |
| Ground cover | [Grass Ground](https://polyhaven.com/a/grass_ground) | 2.51 × 2.51 m |
| Garden path | [Gravel Floor](https://polyhaven.com/a/gravel_floor) | 2.25 × 2.25 m |
| Patio | [Rectangular Paving](https://polyhaven.com/a/rectangular_paving) | 2.00 × 2.00 m |

The benchmark site is synthetic. The rendered decking colour and species, façade opening pattern and underplanting are illustrative. The façade, horizon, bark, foliage and low-wall graphics are original local control assets. WS2 supplies three inferred tree centres and heights from its synthetic scan. Materials never introduce geometric displacement.

The checked-in maps work offline. To regenerate them, install cwebp and run `python3 research/rd-v3/rendering/acquire.py` from the repository root. One upstream transfer reset during discovery. The download path retries transient transport failures and verifies the source checksums before writing local derivatives.
