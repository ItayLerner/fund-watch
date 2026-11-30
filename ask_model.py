"""One door to every AI model. The rest of Noked Watch only ever calls ask_model()."""
import json
import anthropic
from dotenv import load_dotenv

load_dotenv()

with open("models.json", encoding="utf-8") as f:
    ROLES = json.load(f)        # which provider and model each role uses

_anthropic_client = None


def _ask_anthropic(model, effort, prompt, output_type):
    global _anthropic_client
    if _anthropic_client is None:
        _anthropic_client = anthropic.Anthropic()
    extra = {}
    if not model.startswith("claude-haiku"):
        # If a safety filter wrongly declines (it happens with legal or military news),
        # the API retries on a fallback model automatically. Haiku doesn't offer this.
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    response = _anthropic_client.beta.messages.parse(
        model=model,
        max_tokens=16000,
        output_config={"effort": effort},
        messages=[{"role": "user", "content": prompt}],
        output_format=output_type,      # Claude must answer in exactly this shape
        **extra,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"{model} declined to answer")
    return response.parsed_output


# To add another company's models later: write _ask_openai (or similar) with the
# same inputs and outputs, add it here, and change one line in models.json.
PROVIDERS = {"anthropic": _ask_anthropic}


def ask_model(role, prompt, output_type):
    """Send a prompt to the model configured for this role; get back an output_type object."""
    settings = ROLES[role]
    ask = PROVIDERS[settings["provider"]]
    return ask(settings["model"], settings.get("effort", "medium"), prompt, output_type)