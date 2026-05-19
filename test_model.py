"""Quick smoke test — downloads weights if needed, generates a test image."""

import sys
import os

MFLUX_VENV = os.path.expanduser("~/Desktop/mflux-klein")
sys.path.insert(0, os.path.join(MFLUX_VENV, "lib", "python3.14", "site-packages"))

print("Loading Flux2Klein 4B (quantize=4) — downloads ~8GB on first run...")
from mflux.models.flux2.variants import Flux2Klein

model = Flux2Klein(quantize=4)
print("Model loaded.")

print("Generating test image...")
result = model.generate_image(
    seed=42,
    prompt="a red apple on a white table, harsh top lighting",
    num_inference_steps=4,
    height=1024,
    width=1024,
)

out = "test_output.png"
result.image.save(out)
print(f"Saved to {out}")
