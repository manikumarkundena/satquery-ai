import torch
import numpy as np
import rasterio
import geopandas as gpd
import shapely
import cv2
import matplotlib

print("===== SATQUERY ENVIRONMENT =====")

print("PyTorch:", torch.__version__)
print("CUDA:", torch.cuda.is_available())

if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0))
    print(
        "VRAM:",
        round(
            torch.cuda.get_device_properties(0).total_memory / 1024**3,
            2
        ),
        "GB"
    )

print("NumPy:", np.__version__)
print("Rasterio:", rasterio.__version__)
print("GeoPandas:", gpd.__version__)
print("Shapely:", shapely.__version__)
print("OpenCV:", cv2.__version__)
print("Matplotlib:", matplotlib.__version__)

# Small GPU computation test
if torch.cuda.is_available():
    x = torch.randn(1000, 1000, device="cuda")
    y = x @ x
    torch.cuda.synchronize()
    print("GPU computation: SUCCESS")

print("===============================")

