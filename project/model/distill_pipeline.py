import os, pickle, shutil, subprocess, tempfile
import torch
from PIL import Image

SYSTEM = ("You are a financial document assistant. Look at the page and answer the question. "
          "Reply with only the shortest exact answer. If it is not there, reply: not found.")
MAX_PIXELS = 1280 * 32 * 32

def fit(img, max_pixels):
    img = img.convert("RGB")
    scale = (max_pixels / (img.width * img.height)) ** 0.5
    if scale < 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    return img

def read_pages(source, max_pages=4):
    """Image, PDF, DOCX or TXT -> list of page images."""
    if isinstance(source, Image.Image):
        return [source]
    ext = os.path.splitext(source)[1].lower()
    if ext == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(source)
        try:
            if len(pdf) > max_pages:
                print(f"Note: only the first {max_pages} of {len(pdf)} pages are read.")
            images = []
            for index in range(min(len(pdf), max_pages)):
                page = pdf[index]
                try:
                    images.append(page.render(scale=200 / 72).to_pil())
                finally:
                    page.close()
            return images
        finally:
            pdf.close()
    if ext in (".docx", ".doc", ".txt"):
        if shutil.which("soffice") is None:
            raise RuntimeError("LibreOffice (soffice) is required to convert DOCX/TXT files.")
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", d, source],
                           check=True, capture_output=True)
            name = os.path.splitext(os.path.basename(source))[0] + ".pdf"
            return read_pages(os.path.join(d, name), max_pages)
    return [Image.open(source)]

def encode_prompt(processor, images, question, max_pixels, system_prompt=SYSTEM):
    images = [fit(im, max_pixels) for im in images]
    content = [{"type": "image"} for _ in images]
    content.append({"type": "text", "text": f"{system_prompt}\n\nQuestion: {question}"})
    text = processor.apply_chat_template([{"role": "user", "content": content}],
                                         tokenize=False, add_generation_prompt=True)
    return processor(text=[text], images=images, return_tensors="pt")

def load_base(model_id, device=None, max_pixels=MAX_PIXELS):
    from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig
    if device is None:
        device = 0 if torch.cuda.is_available() else "cpu"
    processor = AutoProcessor.from_pretrained(model_id)
    processor.image_processor.size = {"shortest_edge": 256 * 32 * 32, "longest_edge": max_pixels}
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                               bnb_4bit_use_double_quant=True,
                               bnb_4bit_compute_dtype=torch.float16,
                               llm_int8_skip_modules=["visual", "lm_head"])
    model = AutoModelForImageTextToText.from_pretrained(
        model_id, quantization_config=quant, device_map={"": device},
        dtype=torch.float16, attn_implementation="sdpa", low_cpu_mem_usage=True)
    return model, processor

class DocQAPipeline:
    """Pickle-able: stores the trained LoRA weights and settings.
    The base student model is downloaded again (or read from cache) on first use."""
    def __init__(self, base_id, adapter_dir, max_pixels=MAX_PIXELS, max_new_tokens=64):
        self.base_id, self.max_pixels, self.max_new_tokens = base_id, max_pixels, max_new_tokens
        self.files = {}
        for name in os.listdir(adapter_dir):
            p = os.path.join(adapter_dir, name)
            if os.path.isfile(p) and name.startswith("adapter_"):
                with open(p, "rb") as f:
                    self.files[name] = f.read()
        assert "adapter_config.json" in self.files, "No trained adapter found"
        self._model = self._processor = None

    def __getstate__(self):
        state = dict(self.__dict__)
        state["_model"] = state["_processor"] = None
        return state

    def load(self):
        if self._model is None:
            from peft import PeftModel
            base, self._processor = load_base(self.base_id, max_pixels=self.max_pixels)
            with tempfile.TemporaryDirectory() as d:
                for name, data in self.files.items():
                    with open(os.path.join(d, name), "wb") as f:
                        f.write(data)
                self._model = PeftModel.from_pretrained(base, d)
            self._model.eval()
        return self

    @torch.inference_mode()
    def answer(self, images, question, use_adapter=True, system_prompt=SYSTEM,
               max_new_tokens=None):
        self.load()
        inputs = encode_prompt(self._processor, images, question, self.max_pixels,
                               system_prompt=system_prompt).to(self._model.device)
        token_limit = self.max_new_tokens if max_new_tokens is None else max_new_tokens
        def run():
            return self._model.generate(**inputs, do_sample=False, max_new_tokens=token_limit)
        if use_adapter:
            out = run()
        else:
            with self._model.disable_adapter():
                out = run()
        new = out[0, inputs["input_ids"].shape[1]:]
        return self._processor.tokenizer.decode(new, skip_special_tokens=True).strip()

    def __call__(self, file_or_image, question):
        return self.answer(read_pages(file_or_image), question)

    def save(self, path):
        with open(path, "wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load_pickle(path):
        with open(path, "rb") as f:          # only open pickle files you trust
            return pickle.load(f)
