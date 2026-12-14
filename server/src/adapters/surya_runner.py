"""Read one raster using the Surya SDK in its dedicated environment."""

import json
import os
import sys
from io import BytesIO

from PIL import Image


def main() -> None:
    port = int(os.environ.get("PEP45_SURYA_PORT", "11441"))
    if not 1 <= port <= 65535:
        raise ValueError("Port Surya local invalide.")
    os.environ.update(
        SURYA_INFERENCE_URL=f"http://127.0.0.1:{port}/v1",
        SURYA_INFERENCE_BACKEND="llamacpp",
        SURYA_MODEL_CHECKPOINT="datalab-to/surya-ocr-2.5",
        SURYA_INFERENCE_PARALLEL="1",
        HF_HUB_OFFLINE="1",
    )
    from surya import RecognitionPredictor, SuryaInferenceManager

    with Image.open(BytesIO(sys.stdin.buffer.read())) as source:
        image = source.convert("RGB")
    image.thumbnail((2100, 2100), Image.Resampling.LANCZOS)
    predict = RecognitionPredictor(SuryaInferenceManager())
    result = predict([image], skip_labels=[])[0]
    json.dump(result.model_dump(mode="json"), sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
