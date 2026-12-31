"""Replica o fluxo de logs do Genesis Quant para os ultimos 30 minutos.

Faz login em /api/auth/login e le /api/ui/logs/page com hours=0.5.
Nao grava credenciais. O resultado fica em Robo/ops/reviews/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path


DEFAULT_API_BASE = "https://genesis-panel-api.onrender.com"


RULES = [
    {
        "id": "runtime_crash_or_database_error",
        "pattern": re.compile(r"Traceback|OperationalError|\bException\b|out of memory|Instance failed", re.I),
        "priority": "P1",
        "category": "estabilidade",
        "title": "Erro de runtime, memoria ou banco detectado",
        "business": "Manter o robô ativo e preservar a capacidade de decidir e executar ordens.",
        "technical": "Identificar a excecao raiz, aplicar retry/backoff e impedir que um erro isolado derrube o ciclo principal.",
        "acceptance": "Nenhum erro nao tratado encerra o worker; o erro aparece com contexto e o ciclo se recupera.",
    },
    {
        "id": "stale_market_feed",
        "pattern": re.compile(r"CANDLE_STALE|feed sem novo candle|stale_candle", re.I),
        "priority": "P1",
        "category": "dados",
        "title": "Feed de candles atrasado ou congelado",
        "business": "Nao tomar decisoes com dados velhos e voltar a operar assim que o mercado for atualizado.",
        "technical": "Validar timestamp, bloquear novas entradas durante stale e registrar a recuperacao do feed.",
        "acceptance": "O worker bloqueia entrada stale, informa idade/ultimo timestamp e libera somente com candle novo.",
    },
    {
        "id": "direction_conflict",
        "pattern": re.compile(r"DIRECTION_CONFLICT|conflito entre setup e executor", re.I),
        "priority": "P1",
        "category": "correcao_de_ordem",
        "title": "Setup e executor apontaram lados diferentes",
        "business": "Evitar ordem no lado oposto ao sinal confirmado.",
        "technical": "Usar uma unica autoridade de direcao por ciclo e bloquear com telemetria quando houver divergencia.",
        "acceptance": "Nenhuma ordem e enviada quando setup e executor divergem; o motivo fica persistido.",
    },
    {
        "id": "breakout_rejected",
        "pattern": re.compile(r"NO_VALID_SIGNAL|Breakout rejeitado|confirma[cç][oõ]es insuficientes", re.I),
        "priority": "P2",
        "category": "oportunidade_de_entrada",
        "title": "Breakout avaliado, mas rejeitado antes da ordem",
        "business": "Medir quais filtros impedem entradas validas sem aumentar risco de forma cega.",
        "technical": "Registrar cada criterio, score, volume, RSI, tendencia, ATR e motivo final em uma linha estruturada.",
        "acceptance": "Cada rejeicao informa o criterio eliminador e permite comparar sinais rejeitados com o resultado posterior.",
    },
    {
        "id": "live_order_sent",
        "pattern": re.compile(r"order_sent=True|ORDER_SENT|ordem enviada|LIVE_EXECUTION_RESULT.*True", re.I),
        "priority": "P3",
        "category": "evidencia_de_operacao",
        "title": "Ordem real enviada no periodo",
        "business": "Acompanhar se a estrategia esta produzindo execucoes reais e mensuraveis.",
        "technical": "Correlacionar sinal aprovado, ordem enviada, fill, protecao e resultado financeiro.",
        "acceptance": "Toda ordem possui decision_id, candle, lado, quantidade, status de fill e referencia de saida.",
    },
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Revisa os ultimos 30 minutos do genesis-worker no Render")
    parser.add_argument("--api-base", default=os.getenv("GENESIS_PANEL_API_BASE", DEFAULT_API_BASE))
    parser.add_argument("--email", default=os.getenv("GENESIS_PANEL_EMAIL", ""))
    parser.add_argument("--password", default=os.getenv("GENESIS_PANEL_PASSWORD", ""))
    parser.add_argument("--window-minutes", type=int, default=30)
    parser.add_argument("--output-dir", default=str(Path(__file__).resolve().parent / "reviews"))
    return parser.parse_args()


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _json_request(url: str, *, method: str = "GET", payload: dict | None = None, token: str | None = None) -> dict:
    body = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=45) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_logs(api_base: str, email: str, password: str, start: datetime, end: datetime) -> list[dict]:
    if not email or not password:
        raise RuntimeError("GENESIS_PANEL_EMAIL e GENESIS_PANEL_PASSWORD nao configurados")
    base = api_base.rstrip("/")
    session = _json_request(
        f"{base}/api/auth/login",
        method="POST",
        payload={"email": email, "password": password},
    )
    token = str(session.get("access_token") or "").strip()
    if not token:
        raise RuntimeError("Login no Genesis Quant nao retornou access_token")

    rows: list[dict] = []
    before_id = None
    for _ in range(400):
        params = {"hours": max((end - start).total_seconds() / 3600, 0.01), "limit": 250}
        if before_id:
            params["before_id"] = before_id
        payload = _json_request(
            f"{base}/api/ui/logs/page?{urllib.parse.urlencode(params)}",
            token=token,
        )
        page = payload.get("items") or []
        rows.extend(item for item in page if isinstance(item, dict))
        if not payload.get("has_more") or not payload.get("next_before_id"):
            break
        before_id = payload["next_before_id"]
    return rows


def row_text(row: dict) -> str:
    timestamp = row.get("timestamp") or row.get("time") or row.get("createdAt") or ""
    level = row.get("level") or "INFO"
    text = row.get("text") or row.get("message") or row.get("msg") or json.dumps(row, ensure_ascii=False)
    return f"{timestamp} [{level}] {text}"


def identify(rows: list[dict]) -> tuple[dict, list[dict], list[str]]:
    lines = [row_text(row) for row in rows]
    counts = {rule["id"]: 0 for rule in RULES}
    evidence: dict[str, list[str]] = {rule["id"]: [] for rule in RULES}
    for line in lines:
        for rule in RULES:
            if rule["pattern"].search(line):
                counts[rule["id"]] += 1
                if len(evidence[rule["id"]]) < 5:
                    evidence[rule["id"]].append(line[-600:])

    improvements: list[str] = []
    if counts["live_order_sent"]:
        improvements.append("Houve evidencia de ordem real enviada; correlacionar com fill e resultado.")
    if counts["breakout_rejected"] and not counts["live_order_sent"]:
        improvements.append("O worker avaliou sinais, mas nao enviou ordem no periodo; priorizar a matriz de motivos de rejeicao.")
    if not rows:
        improvements.append("Nenhum log retornado para a janela; validar disponibilidade da API ou ausencia de atividade.")
    if counts["stale_market_feed"] == 0 and counts["runtime_crash_or_database_error"] == 0:
        improvements.append("Nao foram detectados stale candle nem crash/banco na janela analisada.")

    return counts, evidence, improvements


def backlog_path(output_dir: Path) -> Path:
    return output_dir / "backlog.json"


def update_backlog(path: Path, counts: dict, evidence: dict, start: datetime, end: datetime) -> list[dict]:
    try:
        backlog = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    except Exception:
        backlog = []
    by_id = {item.get("id"): item for item in backlog if isinstance(item, dict)}
    now = iso(datetime.now(timezone.utc))
    for rule in RULES:
        count = counts.get(rule["id"], 0)
        if not count:
            continue
        item = by_id.get(rule["id"])
        if not item:
            item = {
                "id": rule["id"],
                "title": rule["title"],
                "category": rule["category"],
                "priority": rule["priority"],
                "status": "pendente",
                "business_requirement": rule["business"],
                "technical_requirement": rule["technical"],
                "acceptance_criteria": rule["acceptance"],
                "first_seen": now,
                "occurrences": 0,
            }
            by_id[rule["id"]] = item
        item["last_seen"] = now
        item["last_window"] = {"start": iso(start), "end": iso(end)}
        item["occurrences"] = int(item.get("occurrences", 0)) + count
        item["last_count"] = count
        item["evidence"] = evidence.get(rule["id"], [])
    result = sorted(by_id.values(), key=lambda item: (item.get("status") != "pendente", item.get("priority", "P9"), item.get("title", "")))
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def write_outputs(output_dir: Path, start: datetime, end: datetime, rows: list[dict], counts: dict, evidence: dict, improvements: list[str], backlog: list[dict]) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = end.astimezone().strftime("%Y%m%d_%H%M%S")
    lines = [row_text(row) for row in rows]
    (output_dir / f"logs_{stamp}.log").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    report = output_dir / f"relatorio_{stamp}.md"
    report_lines = [
        f"# Revisao Genesis — janela de 30 minutos",
        "",
        f"- Inicio UTC: `{iso(start)}`",
        f"- Fim UTC: `{iso(end)}`",
        f"- Registros coletados: **{len(rows)}**",
        "",
        "## Resultado",
        "",
    ]
    for text in improvements or ["Nenhuma melhoria automatica identificada."]:
        report_lines.append(f"- {text}")
    report_lines += ["", "## Ocorrencias por classe", ""]
    for key, value in counts.items():
        report_lines.append(f"- `{key}`: **{value}**")
    report_lines += ["", "## Pendencias priorizadas", ""]
    for item in backlog:
        if item.get("last_window", {}).get("start") == iso(start):
            report_lines += [
                f"### {item['priority']} — {item['title']}",
                f"- ID: `{item['id']}` | Status: `{item['status']}` | Ocorrencias acumuladas: {item['occurrences']}",
                f"- Requisito de negocio: {item['business_requirement']}",
                f"- Requisito tecnico: {item['technical_requirement']}",
                f"- Criterio de aceite: {item['acceptance_criteria']}",
                "",
            ]
    report.write_text("\n".join(report_lines), encoding="utf-8")
    (output_dir / "ultimo_relatorio.json").write_text(
        json.dumps({"start": iso(start), "end": iso(end), "counts": counts, "improvements": improvements, "rows": len(rows)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def main() -> int:
    args = parse_args()
    end = datetime.now(timezone.utc)
    start = end - timedelta(minutes=max(args.window_minutes, 1))
    output_dir = Path(args.output_dir).resolve()
    try:
        rows = fetch_logs(args.api_base, args.email, args.password, start, end)
        counts, evidence, improvements = identify(rows)
        backlog = update_backlog(backlog_path(output_dir), counts, evidence, start, end)
        report = write_outputs(output_dir, start, end, rows, counts, evidence, improvements, backlog)
        print(f"Relatorio salvo em: {report}")
        print(f"Registros Render: {len(rows)} | Pendencias no backlog: {len(backlog)}")
        return 0
    except Exception as exc:
        print(f"Falha na revisao Render: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
