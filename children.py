"""The environment inherited by external tools. Trio adds job-specific settings afterwards."""
import os

COMMON = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "LC_MESSAGES",
          "LC_TIME", "LC_NUMERIC", "TZ", "TERM", "COLORTERM", "TMPDIR", "TMP", "TEMP", "LD_LIBRARY_PATH",
          "WSL_DISTRO_NAME")
WSL = ("WSLENV", "WSL_INTEROP")
PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
SIGN_IN = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR",
           "XDG_CONFIG_DIRS", "XDG_DATA_DIRS", "DBUS_SESSION_BUS_ADDRESS", "SSL_CERT_FILE", "SSL_CERT_DIR",
           "NODE_EXTRA_CA_CERTS", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "NO_PROXY", "no_proxy") + PROXIES + WSL
# Where a person keeps models. The access key of Hugging Face has names of its own and stays out.
MODELS = ("HF_HOME", "HF_HUB_CACHE", "HF_DATASETS_CACHE", "HF_HUB_OFFLINE", "TRANSFORMERS_CACHE", "TRANSFORMERS_OFFLINE", "TORCH_HOME", "NLTK_DATA")
# Public certificates only, so that an approved download works behind an office network.
CERTIFICATES = ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")
COMPUTE = ("CUDA_HOME", "CUDA_PATH", "CUDA_VISIBLE_DEVICES", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")
ALLOW = {
    "claude": COMMON + SIGN_IN + ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_TMPDIR"),
    "gpt": COMMON + SIGN_IN + ("CODEX_HOME",),
    "gemini": COMMON + SIGN_IN + ("AGY_HOME", "AGY_CONFIG_DIR", "ANTIGRAVITY_HOME", "GEMINI_CLI_HOME", "GOOGLE_CLOUD_PROJECT"),
    "credit": COMMON + SIGN_IN,  # claude_step supplies its own config and one-step relay credentials
    "experiment": COMMON + COMPUTE + MODELS + CERTIFICATES + ("VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONPATH"),
    "media": COMMON + COMPUTE + MODELS + WSL,
    "beside": COMMON + COMPUTE + MODELS + CERTIFICATES + WSL,  # work beside the rounds, which adds what its AIs need
    "download": COMMON + SIGN_IN,
    "scene": ("PATH",),  # bubblewrap clears even this and supplies the sealed environment
}


def environment(tool, source=None):
    source = os.environ if source is None else source
    return {k: source[k] for k in ALLOW[tool] if k in source}


def hide_proxies(text, env):
    """A connection error can quote the proxy URL, including its password."""
    for k in PROXIES:
        if address := env.get(k):
            bare = address.split("://")[-1].rstrip("/")
            for x in (address, address.replace("/", "\\/"), bare, bare.replace("/", "\\/")):  # JSON may write \/ for /
                if x:
                    text = text.replace(x, "[proxy]")
    return text
