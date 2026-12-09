"""Serve the ReSQ AI jury app on the port used by Hugging Face Spaces."""

import os

import uvicorn


if __name__ == "__main__":
    os.environ["RESQ_REQUIRE_DEMO_AUTH"] = "1"
    uvicorn.run("web_api:app", host="0.0.0.0", port=7860)
