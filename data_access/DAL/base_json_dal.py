import json
import os
from typing import Callable, Any, List

class Base_JSON_DAL:
    @staticmethod
    def _ensure_dir(file_path: str):
        dir_path = os.path.dirname(file_path)
        if dir_path and not os.path.exists(dir_path):
            os.makedirs(dir_path, exist_ok=True)

    @staticmethod
    def read_data(file_path: str) -> List[Any]:
        if not os.path.exists(file_path):
            return []
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = f.read().strip()
                if not data:
                    return []
                return json.loads(data)
        except Exception:
            return []

    @staticmethod
    def write_data(file_path: str, items: Any):
        Base_JSON_DAL._ensure_dir(file_path)
        tmp_file = file_path + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            f.write(json.dumps(items, default=str, indent=2))
        # Atomic replace
        if os.path.exists(file_path):
            os.remove(file_path)
        os.rename(tmp_file, file_path)

    @staticmethod
    def insert(file_path: str, item: Any):
        items = Base_JSON_DAL.read_data(file_path)
        items.append(item)
        Base_JSON_DAL.write_data(file_path, items)

    @staticmethod
    def get_all(file_path: str) -> List[Any]:
        return Base_JSON_DAL.read_data(file_path)

    @staticmethod
    def delete(file_path: str, match_fn: Callable):
        items = Base_JSON_DAL.read_data(file_path)
        items = [item for item in items if not match_fn(item)]
        Base_JSON_DAL.write_data(file_path, items)
