# Third-party notices

ULTRON's source code is offered under GNU GPL version 3 or, at your option, any
later version, as shown in `LICENSE`. The Windows installer also contains
separately licensed software and model files. Those components keep their own
licenses; the ULTRON license does not replace them. Full license texts are
distributed in the installer's `licenses` folder.

## Kokoro speech model and voice data

- The Kokoro-82M model is identified as Apache-2.0 in the upstream model card:
  <https://huggingface.co/hexgrad/Kokoro-82M>
- The packaged ONNX export and voice file come from the upstream
  `kokoro-onnx` model-files release:
  <https://github.com/thewh1teagle/kokoro-onnx/releases>
- The model card documents CC BY 3.0 Koniwa and CC BY 4.0 SIWIS audio among the
  training data. Project attribution references are retained here:
  <https://github.com/hexgrad/Kokoro-82M/blob/main/README.md#creative-commons-attribution>
- Voice names and their documented data references:
  <https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md>

The installer includes the model and voice data locally; ULTRON does not upload
microphone audio to Gemini for speech synthesis. The upstream model license and
the referenced dataset licenses are provided in `licenses/`.

## Kokoro-ONNX

The `kokoro-onnx` Python package is MIT licensed. Its license and source are
available at <https://github.com/thewh1teagle/kokoro-onnx>.

The Kokoro-ONNX dependency uses `phonemizer`, which is GPL-3.0-or-later. Its
license is included in `licenses/Phonemizer-GPL-3.0.txt`; the project source is
at <https://github.com/bootphon/phonemizer>.

## Three.js

The frontend includes Three.js under the MIT License. Its notice and license
are available at <https://threejs.org/license/>.

## Whisper STT, Desktop Window & Audio Capture

- `faster-whisper` and the `Systran/faster-whisper-tiny` CTranslate2 model files
  are MIT licensed (<https://github.com/SYSTRAN/faster-whisper>).
- `pywebview` is BSD-3-Clause licensed (<https://github.com/r0x0r/pywebview>).
- `sounddevice` is MIT licensed (<https://github.com/spatialaudio/python-sounddevice>).

## Python packages

The release build generates `licenses/PYTHON-PACKAGES.txt` and copies license
files found in the installed Python distributions into `licenses/`. Please use
those notices when redistributing the packaged application.
