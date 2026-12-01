from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata


analysis = Analysis(
    ["app.py"],
    binaries=collect_dynamic_libs("mediapipe"),
    datas=[("assets/hand_landmarker.task", "assets"), ("assets/palmcadence.ico", "assets"),
           ("assets/PalmCadenceSpeech.exe", "assets"), ("assets/ggml-small.en-q5_1.bin", "assets")]
    + collect_data_files("cv2", includes=["LICENSE*"])
    + copy_metadata("mediapipe", recursive=True)
    + copy_metadata("pywhispercpp"),
    hooksconfig={"matplotlib": {"backends": ["Agg"]}},
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="PalmCadence",
    console=False,
    upx=False,
    icon="assets/palmcadence.ico",
)
COLLECT(executable, analysis.binaries, analysis.datas, name="PalmCadence", upx=False)
