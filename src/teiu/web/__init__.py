"""A interface web — Fase 3.

O pacote é o **irmão** de [`api.py`](../api.py), não um andar acima dele: os dois
leem a mesma query string pelo mesmo código ([`parametros`](parametros.py)),
chamam a mesma `busca.hibrida`, e divergem só no último passo — um serializa em
JSON, o outro renderiza HTML. A interface nunca faz requisição HTTP à própria
porta; ver P-2 em [plano-fase-3.md](../../../docs/plano-fase-3.md).
"""

from __future__ import annotations
