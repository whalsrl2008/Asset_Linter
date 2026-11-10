# Asset Linter (Blender)

씬의 오브젝트 / 머티리얼 / 셰이더 텍스처 이름을 네이밍 컨벤션에 맞는지 검사하고, 하나씩 넘겨 보면서 고치는 Blender 확장(Extension)입니다. Blender 4.2+ (5.1에서 테스트).

## 설치

플랫폼에 맞는 패키지를 Blender `Edit > Preferences > Get Extensions > ▾ > Install from Disk...`로 설치합니다. Qt 시트 창에 필요한 PySide6 등이 패키지에 들어 있어서 따로 설치할 것이 없습니다.

| 플랫폼 | 패키지 | 비고 |
|---|---|---|
| Windows (x64) | `dist/asset_linter-0.2.1-windows_x64.zip` | Windows 11 + Blender 5.1 / 5.0에서 확인 |
| macOS (Apple Silicon) | `dist/asset_linter-0.2.1-macos_arm64.zip` | macOS 14 이상 |

패키지 다시 만들기 (`asset_linter/wheels`의 wheel을 플랫폼별로 나눠 담음):

```bash
/Applications/Blender.app/Contents/MacOS/Blender --command extension build --split-platforms --source-dir asset_linter --output-dir dist
```

`dist/`는 git에 올리지 않습니다 (`.gitignore`). 배포할 때 위 명령으로 다시 만드세요.

PySide6 Windows wheel을 바꾸면 빌드 전에 반드시 `tools/slim_wheel.py`를 돌립니다. 원본 wheel에는 경로가 151자인 빌드 부산물(`objects-*/…cpp.obj`)이 들어 있습니다. Blender의 Python은 Windows 260자 경로 제한을 넘지 못해서, 사용자 이름이 조금만 길어도 설치가 `[WinError 206]`으로 실패합니다.

```bash
python tools/slim_wheel.py asset_linter/wheels/pyside6_essentials-*-win_amd64.whl
```

컨벤션을 설계하는 방법은 [Convention.md](Convention.md)를 보세요.

## 사용법

3D View 또는 Shader Editor 사이드바(N) → **Asset Linter** 탭

1. **Scope**(Selected / Scene / File)를 고르고 **Scan** → 시트가 만들어집니다. 검사는 세 단계로 나뉘고, 시트는 한 번에 한 단계만 보여 줍니다. Scan을 누르면 오류가 남은 첫 단계가 열립니다.

   | 단계 | 검사 | 시트에 보이는 항목 |
   |---|---|---|
   | **1 Objects** | 오브젝트 이름 | 오브젝트 |
   | **2 Materials** | 머티리얼·텍스처 이름 | 머티리얼, 텍스처 |
   | **3 Export** | USDZ로 내보내기 전 **Flatten** 여부 | 머티리얼 |

   단계 탭의 아이콘이 상태(오류 / 경고 / 통과)를 보여 주고, 현재 단계에 오류가 없으면 **Next:** 버튼으로 다음 단계로 넘어갑니다.
2. 시트: `이름 | 첫 번째 문제 | 제안 이름`. 이름은 시트에서 바로 수정할 수 있고, 상태는 입력하는 즉시 다시 검사됩니다.
3. 항목을 클릭하거나 ◀ ▶ / **Next Issue**로 이동하면:
   - 오브젝트 → 선택 후 View Selected
   - 머티리얼 → 사용하는 오브젝트를 선택해 View Selected, 해당 슬롯 활성화, Shader Editor에 노드 트리 표시 (Shader Editor가 없으면 3D View를 분할해 엽니다)
   - 텍스처 → 위와 같고, Image Texture 노드를 선택해 화면 중앙에 맞춥니다.
4. 하단 상세 박스에서 문제 목록과 기대 형식(`T_<PascalCase>_N`)을 확인하고 **Apply**로 제안 이름을 적용합니다. **Apply All Visible Suggestions**는 현재 필터에 보이는 항목을 한 번에 바꿉니다 (Ctrl+Z로 되돌릴 수 있음).
5. 필터: 단계 탭, Issues Only, 리스트 이름 검색.
6. **별도 창:** Scan 옆 창 아이콘을 누르면 시트가 크기를 바꿀 수 있는 별도 창(Properties 편집기의 Scene 탭)에 열립니다. 창이 넓으면 Info 열(타입·`ifc_class`·텍스처 용도)이 추가됩니다. 이 창에서 항목을 클릭해도 View Selected와 Shader Editor 표시는 메인 창에서 일어납니다.
7. **Objects CSV:** 범위 안 오브젝트를 계층 순서대로 내보냅니다. 열은 이름, Blender 타입, `ifc_class`·`ifc_type`·`ifc_guid`·`device_id`, 부모, 소속 Building·Storey·Space, 계층 경로, 월드 위치·크기(m), 머티리얼, Collection, 숨김 여부이고, 그 밖의 커스텀 프로퍼티는 열로 추가됩니다. **Sheet CSV**는 린트 결과(문제·제안 이름)를 내보냅니다.

## Qt 시트 창 (프로토타입)

PySide6와 [blender-qt](https://pypi.org/project/blender-qt/)를 불러올 수 있으면 Scan 옆에 **Qt** 버튼이 생깁니다. 누르면 Blender 위에 붙어 있는 별도 Qt 창이 열립니다. 이 창에서는 열 정렬(기본: 오류 먼저), 열 너비 조절, 문제 필터, 이름 검색, 여러 행 선택 후 일괄 적용, 이름 셀 더블클릭 편집을 할 수 있습니다. 행을 선택하면 메인 창에서 View Selected와 Shader Editor 표시가 일어납니다.

패널과 같은 **1 Objects → 2 Materials → 3 Export** 단계 탭이 있고, 패널과 서로 동기화됩니다. 단계를 통과하면 **Next** 버튼이 나오고, 3단계에서는 아래 버튼이 **Export USDZ…**로 바뀝니다.

창 크기와 글자는 Blender의 UI 배율(OS 디스플레이 배율 × Resolution Scale)을 따라갑니다. 예를 들어 4K 모니터에서 Windows 150%이면 1.5배로 그립니다. 배율은 창을 처음 열 때 정해지므로, Resolution Scale을 바꾸면 Blender를 다시 시작해야 Qt 창에 반영됩니다.

라이브러리는 Blender Python으로 프로젝트의 `.qtlibs` 폴더에 설치합니다 (약 350MB, Blender 설치 폴더는 건드리지 않음):

```bash
/Applications/Blender.app/Contents/Resources/5.1/python/bin/python3.13 -m pip install --target .qtlibs --no-deps PySide6-Essentials==6.12.0 shiboken6==6.12.0 blender-qt==0.4.2 QDarkStyle==3.2.3 QtPy==2.4.3
```

[QDarkStyleSheet](https://github.com/ColinDuquesnoy/QDarkStyleSheet)(MIT)가 설치되어 있으면 시트 창에 다크 테마가 적용되고, 없으면 Blender 테마 색만 씁니다.

`examples/open_with_linter.py`로 열면 `.qtlibs`가 자동으로 경로에 추가됩니다. Blender 5.1 / macOS(Apple Silicon)에서 확인했고, blender-qt 0.4.2의 macOS 창 붙이기 버그와 Qt 6.12의 정렬·필터 프록시 크래시는 `asset_linter/qt_sheet.py`, `qt_sheet_ui.py`에서 우회합니다.

## Flatten 검사와 USDZ 내보내기 (3단계)

Blender의 USD 내보내기는 Principled BSDF 입력마다 Image Texture만 따라갑니다. 그 사이의 다른 노드는 **경고 없이 건너뛰고 원본 이미지(또는 기본값)를 씁니다**. 그래서 Hue/Saturation/Value 같은 색 조정은 USDZ에서 사라집니다. 3단계는 이런 머티리얼을 내보내기 전에 찾아냅니다. 아래 규칙은 Blender 5.1의 내보내기 결과를 USD로 다시 읽어 확인한 것입니다.

| 판정 | 노드 구성 |
|---|---|
| 통과 (Flat) | Image Texture → BSDF 입력. Reroute, Normal Map(Normal), Separate Color RGB(채널), Mapping·UV Map(텍스처 좌표) 경유 |
| 오류 | 그 밖의 노드 경유 (Hue/Sat/Val, Bright/Contrast, Gamma, Invert, RGB Curves, Color Ramp, Mix, Math …), 노드 그룹, 절차적 텍스처, 버텍스 컬러: **내보내지지 않음** |
| 오류 | Bump: 높이 텍스처가 노멀 맵 자리에 그대로 들어감 |
| 경고 | Principled가 아닌 BSDF·Mix Shader(근사치로 변환), 내보내지 않는 입력(Subsurface 등), Displacement |

내보내지는 입력: Base Color, Roughness, Metallic, Normal, Alpha, IOR, Coat Weight, Coat Roughness, Specular IOR Level, Emission Color(Emission Strength가 0보다 클 때).

항목을 고르면 Shader Editor에서 문제가 된 노드를 선택해 보여 줍니다. 3단계 아래 **Export USDZ**는 다시 스캔한 뒤 세 단계 중 하나라도 오류가 있으면 내보내지 않습니다. 파일 브라우저에서 **Export Anyway**를 켜면 그래도 내보냅니다. Scope가 Selected면 선택한 오브젝트만 내보냅니다.

## 컨벤션 (Naming Convention 하위 패널)

| 대상 | 기본 규칙 |
|---|---|
| 오브젝트 | 타입별 접두사 `SM_` 스태틱 메시, `SK_` 아마추어로 변형되는 메시, `SKEL_` 아마추어, `LGT_` 라이트, `CAM_` 카메라 + PascalCase 본문 |
| 머티리얼 | `M_` + PascalCase |
| 텍스처 | `T_` + PascalCase + 용도 접미사 |

텍스처 용도는 노드 연결을 따라가 자동 감지합니다 (Principled BSDF 입력, Normal Map, Bump, Displacement 등). 여러 채널에 쓰이면 Packed(`_ORM`)로 봅니다. 감지가 틀리면 상세 박스의 **Usage**에서 직접 바꿀 수 있습니다.

| 용도 | 접미사 | 용도 | 접미사 |
|---|---|---|---|
| Base Color | `_D` | Emission | `_E` |
| Normal | `_N` | Alpha | `_A` |
| Roughness | `_R` | Height | `_H` |
| Metallic | `_M` | Packed | `_ORM` |
| Specular | `_S` | | |

공통 검사: 한글 등 비ASCII 문자, 공백, 허용되지 않는 문자, Blender 자동 번호(`.001`), 텍스처 이름의 파일 확장자, 최대 길이, 대상별 선택 정규식.

제안 이름은 기존 이름에서 접두사·`.001`·확장자·용도 단어(`diff`, `nor`, `4k` 등)를 걷어내고 규칙대로 다시 조립하며, 이름이 겹치면 `_01`, `_02`를 붙입니다. 예: `wood_floor_nor_gl_4k.png` → `T_WoodFloor_N`.

컨벤션은 씬에 저장되고, **Save / Load Convention**으로 JSON 파일로 팀과 공유할 수 있습니다. **Export Sheet (CSV)**로 결과를 내보낼 수 있습니다.

## 테스트

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tests/run_tests.py
```
