"""台帳2件の修正: 複数行 append の引数長分割と背景色 style 漏れ。"""

import json
from types import SimpleNamespace

from fake_gateway import FakeGateway, make_state

from sheet_writer.config import ColumnPolicy, Target
from sheet_writer.gateway import CliGateway
from sheet_writer.writer import append_rows

DUMMY_ID = "dummy-spreadsheet-id-0001"
GRAY = {"red": 0.85, "green": 0.85, "blue": 0.85}
STYLE_GRAY = {"rgbColor": GRAY}
STYLE_WHITE = {"rgbColor": {"red": 1.0, "green": 1.0, "blue": 1.0}}


class RecordingRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, *args, **kwargs):
        self.calls.append(list(cmd))
        return SimpleNamespace(
            stdout=json.dumps({"updatedRange": "'タブ'!A5:B14"}),
            stderr="",
            returncode=0,
        )

    def bodies(self):
        return [
            json.loads(cmd[cmd.index("--json") + 1])
            for cmd in self.calls
            if "--json" in cmd
        ]


def test_batch_update_is_chunked_under_arg_limit():
    runner = RecordingRunner()
    gateway = CliGateway(runner=runner)
    requests = [
        {"repeatCell": {"cell": {"userEnteredFormat": {"x": "あ" * 4000}}, "i": i}}
        for i in range(40)
    ]
    gateway.batch_update(DUMMY_ID, requests)
    assert len(runner.calls) > 1
    sent = []
    for cmd, body in zip(runner.calls, runner.bodies()):
        assert len(cmd[cmd.index("--json") + 1].encode("utf-8")) < 128_000
        sent.extend(body["requests"])
    assert sent == requests


def test_append_values_is_chunked_and_returns_first_range():
    runner = RecordingRunner()
    gateway = CliGateway(runner=runner)
    rows = [["あ" * 4000, str(i)] for i in range(40)]
    gateway.append_values(DUMMY_ID, "'タブ'!A:B", rows)
    assert len(runner.calls) > 1
    sent = []
    for body in runner.bodies():
        sent.extend(body["values"])
    assert sent == rows


def test_update_values_chunks_with_offset_ranges():
    runner = RecordingRunner()
    gateway = CliGateway(runner=runner)
    rows = [["あ" * 4000, str(i)] for i in range(40)]
    gateway.update_values(DUMMY_ID, "'タブ'!A5:B44", rows)
    assert len(runner.calls) > 1
    ranges = [
        json.loads(cmd[cmd.index("--params") + 1])["range"] for cmd in runner.calls
    ]
    assert ranges[0].startswith("'タブ'!A5:")
    # 2 チャンク目は 1 チャンク目の行数ぶん下から始まる
    first_rows = len(runner.bodies()[0]["values"])
    assert ranges[1].startswith(f"'タブ'!A{5 + first_rows}:")


def test_parity_uses_background_color_style(m):
    # 交互色が backgroundColorStyle だけで表れている場合も、同パリティ
    # （白）行を継承元に選び、グレーを持ち込まない
    values = [["名前", "メモ"], ["a", "1"], ["b", "2"], ["c", "3"]]
    formats = [
        [{}, {}],
        [{"backgroundColorStyle": STYLE_WHITE}, {"backgroundColorStyle": STYLE_WHITE}],
        [{"backgroundColorStyle": STYLE_GRAY}, {"backgroundColorStyle": STYLE_GRAY}],
        [{"backgroundColorStyle": STYLE_WHITE}, {"backgroundColorStyle": STYLE_WHITE}],
    ]
    state = make_state(
        values,
        column_widths=[100, 300],
        row_heights=[38, 26, 26, 26],
        cell_formats=formats,
    )
    gateway = FakeGateway(state)
    target = Target(
        spreadsheet_id=DUMMY_ID,
        tab="テストタブ",
        columns={
            "A": ColumnPolicy(mode="fit"),
            "B": ColumnPolicy(mode="wrap", width_px=300),
        },
        background_rule=False,
    )
    append_rows(gateway, target, [["d", "4"]], m)
    for cell in gateway.state.cell_formats[4]:
        assert cell.get("backgroundColorStyle") == STYLE_GRAY
