import os
from pathlib import Path
from dotenv import load_dotenv
from utils.paths import get_base_dir

# Locate project root directory
BASE_DIR = get_base_dir()
env_path = BASE_DIR / ".env"
load_dotenv(dotenv_path=env_path)

cg_api_key = os.getenv("CG_API_KEY", "").strip()
openai_api_key = os.getenv("OPENAI_API_KEY", "").strip()

# Prompt template
template_path_str = os.getenv("PROMPT_TEMPLATE", "./prompt_template.txt")
template_file = BASE_DIR / template_path_str if not os.path.isabs(template_path_str) else Path(template_path_str)

if template_file.exists():
    with open(template_file, "r", encoding="utf-8") as f:
        prompt_template = f.read()
else:
    prompt_template = "Analyze the crypto market data and return BUY, SELL, or NEUTRAL recommendation."

# Trading Settings
tp = float(os.getenv("TAKE_PROFIT", "20.0"))
sl = float(os.getenv("STOP_LOSS", "10.0"))
qty = float(os.getenv("ORDER_AMOUNT", "50.0"))
price_change = float(os.getenv("PRICE_CHANGE", "3.0"))

# Pool Safety Checks (Honeypot prevention)
min_volume_24h = float(os.getenv("MIN_VOLUME_24H", "1000000.0"))
min_reserves_usd = float(os.getenv("MIN_RESERVES_USD", "1000000.0"))
min_buys_24h = float(os.getenv("MIN_BUYS_24H", "1000.0"))
