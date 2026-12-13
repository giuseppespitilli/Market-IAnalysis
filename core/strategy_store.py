"""
strategy_store.py
-------------------
Persistenza delle strategie di trading su disco in formato JSON,
con indice SQLite leggero per la tabella UI.

~/.cryptotrader/strategies/
    nome_strategia_20260701_120000.json
    _index.db
"""

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.config_manager import CONFIG_DIR

logger = logging.getLogger("cryptotrader.strategy_store")

STRATEGIES_DIR = CONFIG_DIR / "strategies"
INDEX_DB_FILE = STRATEGIES_DIR / "_index.db"


@dataclass
class StrategyMetadata:
    strategy_id: str
    name: str
    version: str
    has_model: bool
    created_at: Optional[datetime]
    modified_at: Optional[datetime]


def _safe_filename(name: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in name)
    safe = safe.strip().replace(" ", "_")[:40]
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"{safe}_{timestamp}"


def _get_connection() -> sqlite3.Connection:
    STRATEGIES_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(INDEX_DB_FILE))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS strategy_index (
            strategy_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            version TEXT NOT NULL,
            has_model INTEGER NOT NULL DEFAULT 0,
            created_at_utc TEXT NOT NULL,
            modified_at_utc TEXT NOT NULL
        )
    """)
    return conn


def save_strategy(strategy: Dict[str, Any], strategy_id: Optional[str] = None) -> str:
    STRATEGIES_DIR.mkdir(parents=True, exist_ok=True)
    if strategy_id is None:
        strategy_id = _safe_filename(strategy.get("name", "strategia"))
    file_path = STRATEGIES_DIR / f"{strategy_id}.json"
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(strategy, f, indent=2, ensure_ascii=False)
    has_model = bool(strategy.get("entry", {}).get("model", {}).get("enabled", False))
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_connection()
    with conn:
        conn.execute("""
            INSERT INTO strategy_index
                (strategy_id, name, version, has_model, created_at_utc, modified_at_utc)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(strategy_id) DO UPDATE SET
                name = excluded.name,
                version = excluded.version,
                has_model = excluded.has_model,
                modified_at_utc = excluded.modified_at_utc
        """, (strategy_id, strategy.get("name", ""), strategy.get("version", "1.0"),
              1 if has_model else 0, now, now))
    conn.close()
    return strategy_id


def load_strategy(strategy_id: str) -> Optional[Dict[str, Any]]:
    file_path = STRATEGIES_DIR / f"{strategy_id}.json"
    if not file_path.is_file():
        return None
    try:
        with open(file_path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Impossibile caricare la strategia %s: %s", strategy_id, exc)
        return None


def list_strategies() -> List[StrategyMetadata]:
    if not INDEX_DB_FILE.is_file():
        return []
    try:
        conn = _get_connection()
        cursor = conn.execute(
            "SELECT strategy_id, name, version, has_model, created_at_utc, modified_at_utc "
            "FROM strategy_index ORDER BY modified_at_utc DESC"
        )
        rows = cursor.fetchall()
        conn.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile leggere l'indice strategie: %s", exc)
        return []
    results = []
    for strategy_id, name, version, has_model, created_str, modified_str in rows:
        try:
            created_at = datetime.fromisoformat(created_str)
        except (ValueError, TypeError):
            created_at = None
        try:
            modified_at = datetime.fromisoformat(modified_str)
        except (ValueError, TypeError):
            modified_at = None
        results.append(StrategyMetadata(
            strategy_id=strategy_id, name=name, version=version,
            has_model=bool(has_model), created_at=created_at, modified_at=modified_at,
        ))
    return results


def delete_strategy(strategy_id: str) -> None:
    file_path = STRATEGIES_DIR / f"{strategy_id}.json"
    try:
        file_path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Impossibile eliminare il file strategia: %s", exc)
    try:
        conn = _get_connection()
        with conn:
            conn.execute("DELETE FROM strategy_index WHERE strategy_id = ?", (strategy_id,))
        conn.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile aggiornare l'indice: %s", exc)
