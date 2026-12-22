# ot_lab: 包絡の OT（変位補間）の改良を Python で試すための入口と出口（開発用のツール）。
#   ot_lab dump  … OT にかける前の入力（揃えた base/target・平均・帯）と現行の OT の出力を npy で書き出す
#   ot_lab synth … npy の包絡を、アプリと同じ WORLD の Synthesis で WAV にする
# ルートの CMakeLists.txt から add_subdirectory で読み込む。配布物には含めない（build.yml は
# bin/ の morphingAlignerCpp だけを拾う）。Python の側は同じフォルダの otlab/ と README.md を参照。
add_executable(ot_lab ot_lab.cpp)
target_link_libraries(ot_lab PRIVATE morphaligner_core)
