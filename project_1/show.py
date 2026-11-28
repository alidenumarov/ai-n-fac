"""Сводка журнала calls.jsonl: исходы, токены, секунды и цена.

    uv run show.py

Строки разбиты по модели и шагу: choice это подбор фильма (один запрос
пользователя), memory это опыт с памятью модели. Цена считается по usage из
ответа и прайсу в kino.PRICE. Локальная модель бесплатна, поэтому рядом
показано, сколько тот же запрос стоил бы на gpt-6-luna.
"""

import json
from collections import Counter, defaultdict

import kino

LUNA = kino.PRICE["gpt-6-luna"]


def read():
    if not kino.LOG.exists():
        return []
    return [json.loads(x) for x in kino.LOG.read_text(encoding="utf-8")
            .splitlines() if x.strip()]


def main():
    rows = read()
    if not rows:
        print("Журнал пуст: сначала uv run kino.py или uv run check.py")
        return
    groups = defaultdict(list)
    for r in rows:
        groups[(r.get("model"), r.get("step", "choice"))].append(r)
    print(f"Строк в журнале: {len(rows)}")
    print(f"Исходы всего: {dict(Counter(r.get('outcome') for r in rows))}")
    total_usd = sum(r.get("usd") or 0 for r in rows)
    print(f"Потрачено всего: ${total_usd:.4f}")
    for (model, step), items in sorted(groups.items(), key=str):
        with_usage = [r for r in items if r.get("usage")]
        prompt = sum(r["usage"].get("prompt_tokens") or 0 for r in with_usage)
        output = sum(r["usage"].get("completion_tokens") or 0
                     for r in with_usage)
        usd = sum(r.get("usd") or 0 for r in items)
        seconds = [r["seconds"] for r in items if "seconds" in r]
        rejected = sum(len(r.get("rejected") or []) for r in items)
        n = len(with_usage) or 1
        luna = (prompt * LUNA[0] + output * LUNA[1]) / 1e6 / n
        print(f"\n{model} · {step}: вызовов {len(items)}")
        print(f"  исходы: {dict(Counter(r.get('outcome') for r in items))}")
        if step == "choice":
            print(f"  чужих id отклонено: {rejected}")
        print(f"  токены: вход {prompt}, выход {output}; на вызов в среднем "
              f"{prompt / n:.0f} + {output / n:.0f}")
        if seconds:
            print(f"  секунды: в среднем {sum(seconds) / len(seconds):.1f}, "
                  f"максимум {max(seconds):.1f}")
        print(f"  цена: ${usd:.4f} всего, ${usd / len(items):.6f} за вызов")
        if usd == 0 and with_usage:
            print(f"  на gpt-6-luna тот же вызов стоил бы ${luna:.6f} "
                  f"(${luna * 1000:.2f} за 1000 запросов)")


if __name__ == "__main__":
    main()
