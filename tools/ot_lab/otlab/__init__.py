"""包絡の OT（変位補間）の改良を試すための Python 側（開発用）。

- dump: ``bin/ot_lab dump`` が書いたフォルダの読み込みと、``bin/ot_lab synth`` による合成
- transport: 現行の OT（src/envelope_transport.cpp）の Python 版。改良案の土台
- metrics: 包絡の評価の指標
- variants: 比べる混ぜ方の一覧（改良案はここに足す）
"""
