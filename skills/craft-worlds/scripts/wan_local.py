"""Self-hosted Wan2.2 TI2V. No remote inference or implicit weight download."""
from pathlib import Path


class InputError(ValueError):
    """A diagnostic with no provider response or credential data."""


class WanLocal:
    def __init__(self, weights, output, *, width=1280, height=704, steps=30):
        self.weights = Path(weights)
        self.output = Path(output)
        self.width, self.height, self.steps = width, height, steps
        self.pipe = None

    def load(self):
        import torch
        from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
        if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
            raise InputError("Wan requires a CUDA GPU with bfloat16 support.")
        if not (self.weights / 'model_index.json').is_file():
            raise InputError("Set WAN_MODEL_DIR to the local TI2V-5B Diffusers snapshot.")
        vae = AutoencoderKLWan.from_pretrained(
            str(self.weights), subfolder='vae', torch_dtype=torch.float32,
            local_files_only=True, use_safetensors=True)
        pipe = WanImageToVideoPipeline.from_pretrained(
            str(self.weights), vae=vae, torch_dtype=torch.bfloat16,
            image_encoder=None, image_processor=None, expand_timesteps=True,
            local_files_only=True, use_safetensors=True)
        pipe.enable_model_cpu_offload()
        pipe.vae.enable_tiling()
        pipe.set_progress_bar_config(disable=True)
        self.pipe = pipe

    def generate(self, image, prompt, negative, seconds, aspect, seed):
        import torch
        from PIL import Image, ImageOps
        from diffusers.utils import export_to_video
        if self.pipe is None:
            self.load()
        w, h = self.width, self.height
        if aspect == '9:16':
            w, h = h, w
        with Image.open(image) as source:
            first = ImageOps.fit(ImageOps.exif_transpose(source).convert('RGB'), (w, h))
        # Wan encodes groups of four frames after the first keyframe.
        frames = ((round(seconds * 24) + 2) // 4) * 4 + 1
        with torch.inference_mode():
            video = self.pipe(image=first, prompt=prompt, negative_prompt=negative,
                              width=w, height=h, num_frames=frames, guidance_scale=5.0,
                              num_inference_steps=self.steps,
                              generator=torch.Generator(device='cpu').manual_seed(seed)).frames[0]
        export_to_video(video, str(self.output), fps=24)
        return self.output
