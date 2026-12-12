# DFC2020 Dataset Documentation (`CopernicusBenchDFC2020S2`)

## 1. Selected Benchmark Version & Provenance

SatQuery AI uses the **Copernicus-Bench DFC2020-S2** benchmark packaging (`CopernicusBenchDFC2020S2`), derived from the **2020 IEEE GRSS Data Fusion Contest (DFC2020)** high-resolution land-cover segmentation benchmark.

- **Distribution URL:** `https://huggingface.co/datasets/wangyi111/Copernicus-Bench/resolve/9d252acd3aa0e3da3128e05c6f028647f0e48e5f/l2_dfc2020_s1s2/dfc2020.zip`
- **Archive Size:** `8,755,471,893` bytes (~8.15 GiB / 8.75 GB)
- **Archive SHA-256:** `5fef94b3481489941f3d409db25615212cc17f906cee48fdbe29b7bccedbc9fd`
- **License:** **CC BY 4.0** (as published in Copernicus-Bench; derived from IEEE GRSS Data Fusion Contest 2020).
- **Required Citations / Attribution:**
  - IEEE GRSS Image Analysis and Data Fusion Technical Committee — *2020 IEEE GRSS Data Fusion Contest* (`https://ieee-dataport.org/competitions/2020-ieee-grss-data-fusion-contest`)
  - Schmitt, M., Prexl, J., Ebel, P., Liebel, L., & Zhu, X. X. (2020). *Weakly Supervised Semantic Segmentation of Satellite Images for Land Cover Mapping -- Challenges and Opportunities.*
  - Wang, Y., et al. (2025). *Copernicus-Bench: A Hierarchical Benchmark for Copernicus Sentinels.* `arXiv:2503.11849`.

## 2. Official Benchmark Splits & Provenance

As documented in Copernicus-Bench (`arXiv:2503.11849`), `DFC2020-S1` and `DFC2020-S2` take the 5,128 Sentinel-1/2 images and 10 m high-resolution labels from the original IEEE GRSS DFC2020 test set (`ROIs0000_test`) and split them into `3,156 / 986 / 986` train/val/test subsets (`dfc-train-new.csv`, `dfc-val-new.csv`, `dfc-test-new.csv`), without retaining geolocation or acquisition timestamp metadata.

To ensure reproducible, leak-free evaluation, SatQuery AI preserves the official Copernicus-Bench split manifests verbatim (zero filename or image overlap across splits):

| Split | Manifest File | Patch Count |
| --- | --- | ---: |
| `train` | `dfc-train-new.csv` | 3,156 |
| `val` | `dfc-val-new.csv` | 986 |
| `test` | `dfc-test-new.csv` | 986 |
| **Total** | | **5,128** |

## 3. Imagery Format (Sentinel-2 Multispectral)

Each sample is a GeoTIFF (`s2/*.tif`) of shape `(13, 256, 256)`, `dtype=uint16`, `nodata=None`, representing 10 m ground sample distance (GSD) patches (20 m and 60 m bands are upsampled to 256×256).

| Index (0-based) | Band | Description | Central Wavelength (nm) | Native GSD |
| ---: | --- | --- | ---: | ---: |
| 0 | `B01` | Coastal aerosol | 442.7 | 60 m |
| 1 | `B02` | Blue | 492.4 | 10 m |
| 2 | `B03` | Green | 559.8 | 10 m |
| 3 | `B04` | Red | 664.6 | 10 m |
| 4 | `B05` | Vegetation Red Edge 1 | 704.1 | 20 m |
| 5 | `B06` | Vegetation Red Edge 2 | 740.5 | 20 m |
| 6 | `B07` | Vegetation Red Edge 3 | 782.8 | 20 m |
| 7 | `B08` | NIR | 832.8 | 10 m |
| 8 | `B8A` | Narrow NIR | 864.7 | 20 m |
| 9 | `B09` | Water vapour | 945.1 | 60 m |
| 10 | `B10` | SWIR - Cirrus | 1373.5 | 60 m |
| 11 | `B11` | SWIR 1 | 1613.7 | 20 m |
| 12 | `B12` | SWIR 2 | 2202.4 | 20 m |

- **RGB Composite Indices:** `(B04, B03, B02)` = `(3, 2, 1)` (1-based GeoTIFF bands `[4, 3, 2]`).
- **Radiometric Scale:** Sentinel-2 L1C Top-of-Atmosphere (TOA) digital numbers (`uint16`). Bright clouds or specular surfaces can exceed `10,000` (observed up to `23,535` in inspected samples).

## 4. Label Definitions & Class Mapping

Ground-truth masks (`dfc/*.tif`) have shape `(1, 256, 256)`, `dtype=int32`, `nodata=None`, using the simplified IGBP 10-class DFC2020 scheme. Because **Savanna (3)** and **Snow/Ice (8)** are absent from the DFC2020 high-resolution evaluation masks and **Background (0)** is unlabeled/ignored, SatQuery AI maps the raw codes to **8 contiguous training classes** (`0..7`) with `ignore_index = 255`:

| Raw ID | Raw IGBP-DFC Name | Mapped Train ID | Palette Hex | Notes |
| ---: | --- | ---: | --- | --- |
| 0 | Background | `255` (ignore) | `#000000` | Unlabeled / ignored |
| 1 | Forest | `0` | `#009900` | Evergreen/Deciduous/Mixed forest |
| 2 | Shrubland | `1` | `#c6b044` | Closed/open shrublands |
| 3 | Savanna | `255` (ignore) | `#fbff13` | Not present in DFC2020 HR labels |
| 4 | Grassland | `2` | `#b6ff05` | Herbaceous/grassland cover |
| 5 | Wetlands | `3` | `#27ff87` | Permanent wetlands |
| 6 | Croplands | `4` | `#c24f44` | Cropland & natural vegetation mosaic |
| 7 | Urban/Built-up | `5` | `#a5a5a5` | Impervious & built-up structures |
| 8 | Snow/Ice | `255` (ignore) | `#69fff8` | Not present in DFC2020 HR labels |
| 9 | Barren | `6` | `#f9ffa4` | Barren or sparsely vegetated land |
| 10 | Water | `7` | `#1c0dff` | Inland & coastal water bodies |

## 5. Known Limitations & Leakage Considerations

1. **Stripped Spatial Metadata / Identity Pixel Transform:** In `CopernicusBenchDFC2020S2` (`dfc2020.zip`), GeoTIFF coordinate metadata is stripped to an identity pixel-grid transform (`CRS=EPSG:4326`, `transform=Affine(1.0, 0.0, 0.0, 0.0, 1.0, 0.0)`, `bounds=BoundingBox(left=0.0, bottom=256.0, right=256.0, top=0.0)`), and band descriptions are `(None, ...)` (band order follows the SEN12MS / DFC2020 schema). Consequently, spatial distance between patches cannot be verified from GeoTIFF headers alone, and patches in `dfc-{train,val,test}-new.csv` are sub-sampled from `ROIs0000_test`. We preserve the official Copernicus-Bench split manifests strictly to avoid cross-split leakage and remain directly comparable to published Copernicus-Bench results.
2. **L1C TOA vs. L2A Surface Reflectance:** DFC2020 uses Sentinel-2 **L1C (TOA, 13 bands including B10 Cirrus)** whereas live Copernicus Data Space Ecosystem queries often serve **L2A (Surface Reflectance, 12 bands without B10)** or L1C. Model input bands and normalization must explicitly account for L1C vs. L2A availability during production inference.
3. **Class Imbalance:** Land-cover pixels are heavily skewed toward dominant classes (e.g., Forest, Croplands, Water), while Shrubland and Wetlands represent much smaller fractions.

