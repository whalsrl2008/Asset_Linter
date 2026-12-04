# Asset Linter (Blender)

씬의 오브젝트 / 머티리얼 / 셰이더 텍스처 이름을 네이밍 컨벤션에 맞는지 검사하고, 하나씩 넘겨 보면서 고치는 Blender 확장(Extension)입니다. Blender 4.2+ (5.0 / 5.1 / 5.2에서 테스트).

## 설치

플랫폼에 맞는 패키지를 Blender `Edit > Preferences > Get Extensions > ▾ > Install from Disk...`로 설치합니다. Qt 시트 창에 필요한 PySide6 등이 패키지에 들어 있어서 따로 설치할 것이 없습니다.

| 플랫폼 | 패키지 | 비고 |
|---|---|---|
| Windows (x64) | `dist/asset_linter-0.4.10-windows_x64.zip` | Windows 11 + Blender 5.2 / 5.1 / 5.0에서 확인 |
| macOS (Apple Silicon) | `dist/asset_linter-0.4.10-macos_arm64.zip` | macOS 14 이상, Blender 5.2 / 5.1에서 확인 |

패키지 다시 만들기 (`asset_linter/wheels`의 wheel을 플랫폼별로 나눠 담음):

```bash
mkdir -p dist && /Applications/Blender.app/Contents/MacOS/Blender --command extension build --split-platforms --source-dir asset_linter --output-dir dist
```

`dist/`는 git에 올리지 않습니다 (`.gitignore`). 배포할 때 위 명령으로 다시 만드세요.

PySide6 Windows wheel을 바꾸면 빌드 전에 반드시 `tools/slim_wheel.py`를 돌립니다. 원본 wheel에는 경로가 151자인 빌드 부산물(`objects-*/…cpp.obj`)이 들어 있습니다. Blender의 Python은 Windows 260자 경로 제한을 넘지 못해서, 사용자 이름이 조금만 길어도 설치가 `[WinError 206]`으로 실패합니다.

```bash
python tools/slim_wheel.py asset_linter/wheels/pyside6_essentials-*-win_amd64.whl
```

컨벤션을 설계하는 방법은 [Convention.md](Convention.md)를 보세요.

## 사용법

3D View 또는 Shader Editor 사이드바(N) → **Asset Linter** 탭 → **Asset Linter 열기**. 스캔, 검사, 수정, 이름 규칙, 내보내기는 모두 이 Qt 창에서 합니다. 창이 닫혀 있으면 애드온은 씬을 검사하지 않습니다.

1. **Scope**(Selected / Scene / File)를 고르고 **Scan** → 시트가 만들어집니다. 검사는 일곱 단계로 나뉘고, 시트는 한 번에 한 단계만 보여 줍니다. Scan을 누르면 오류가 남은 첫 단계가 열립니다.

   | 단계 | 검사 | 시트에 보이는 항목 |
   |---|---|---|
   | **1 Scale** | Scale Normalize: 모든 오브젝트의 스케일이 1, 1, 1인지 | 오브젝트 (인스턴스는 한 줄) |
   | **2 Origin** | 모델마다 원점이 설치 위치(mount) 규칙에 맞는지, 또는 직접 지정 | 지오메트리가 있는 오브젝트 (바닥 Plane·벽 제외, 인스턴스는 한 줄) |
   | **3 Hierarchy** | 바닥 Plane 위 오브젝트를 공간(Empty)으로 묶기 | 벽, 바닥 Plane, 그 위에 설 수 있는 오브젝트 |
   | **4 Front** | 모델마다 전면이 컨벤션의 전면 축을 향하는지 | 메시 오브젝트 (바닥 Plane·벽 제외, Curve·Light·Empty 등은 검사 안 함, 인스턴스는 한 줄) |
   | **5 Objects** | 오브젝트 이름 | 오브젝트 |
   | **6 Materials** | 머티리얼·텍스처 이름 | 머티리얼, 텍스처 |
   | **7 Export** | USDZ로 내보내기 전 **Flatten** 여부 | 머티리얼 |

   **Geometry 단계 — 노멀:** 면은 보이는 쪽을 향해야 합니다. 물체는 바깥쪽, 안에서 보는 실내 공간(방)은 안쪽입니다. 다른 오브젝트를 통째로 품은 닫힌 메시나 IfcSpace는 실내로 추정하고, 상세 패널의 **Normals**(Auto / Outward / Inward, 커스텀 프로퍼티 `normals`)로 바꿀 수 있습니다. 닫힌 메시는 기대 방향과 다른 면, 열린 메시는 이웃 면과 반대인 소수 쪽 면이 오류이고, Fix는 그 면만 뒤집습니다(인스턴스는 함께). 와이어·바운드 표시나 렌더 제외 오브젝트는 검사하지 않습니다. 지금 노멀이 맞다면(양면 잎, 데칼 등) **Keep As Is**(현재대로 유지)로 그대로 통과시킬 수 있습니다. 메시 데이터에 노멀의 지문(`normals_kept`)이 남아 메시가 바뀌기 전까지 통과하고, 면을 고치거나 **Check Again**(다시 검사)을 누르면 다시 검사합니다. 시트의 **Keep Selected As Is**로 여러 개를 한 번에 할 수도 있습니다.

   **Scale 단계 (Scale Normalize):**
   - 스케일(Delta Scale 포함)이 1, 1, 1이 아닌 오브젝트는 **오류**입니다. 음수 스케일(미러)도 같습니다. 오류가 남아 있으면 Export USDZ가 막힙니다(Export Anyway로만 통과).
   - **Fix**는 스케일을 데이터에 굽고 오브젝트 스케일을 1로 돌립니다. 화면에서는 아무것도 움직이지 않고, 자식도 제자리에 있습니다. 미러였으면 면 방향(노멀)도 바로잡습니다. Empty는 표시 크기에 반영합니다.
   - 같은 데이터를 쓰는 인스턴스가 모두 같은 스케일이면 함께 적용됩니다. 인스턴스끼리 스케일이 다르면 한 메시로 두 크기를 표현할 수 없어서 일괄 Fix에서는 건너뜁니다(인스턴스를 말없이 깨지 않도록). 상세 패널(또는 Blender 패널)의 버튼으로 해결합니다.
     - **Make Single User & Apply:** 같은 메시를 쓰는 오브젝트를 스케일별로 묶어, 스케일 1인 묶음(없으면 가장 큰 묶음)은 원래 메시를 쓰고 나머지 묶음은 각자 메시 복사본을 받은 뒤 적용합니다. 같은 스케일끼리는 계속 인스턴스이고, 화면에서는 아무것도 움직이지 않습니다.
     - **Reset to 1, 1, 1:** 굽지 않고 스케일 값만 1로 바꿉니다. 오브젝트가 화면에서 줄어들거나 커집니다. 스케일이 1이 아닌 오브젝트면 언제든 쓸 수 있습니다.
   - Armature는 본·포즈·스킨 메시가 함께 얽혀 있어 자동 Fix 없이 오류만 표시합니다(Blender에서 Ctrl+A로 적용).
   - 이후 단계(원점·전면)가 모두 로컬 바운딩박스를 기준으로 하므로 맨 앞에 둡니다.

   **Origin 단계:**
   - **원점 규칙:** 바닥 물체는 바운딩박스 아랫면 중심, 벽 물체는 벽과 닿는 옆면 중심, 천장 물체는 윗면 중심에 원점이 있어야 합니다. 각 축 크기의 1% 이내면 통과입니다.
     - 설치 위치는 커스텀 프로퍼티 `mount`(`floor` / `wall` / `ceiling`)로 정합니다. 없으면 원점이 놓인 면으로 추정합니다. 어느 면에도 없으면, 옆면이 벽에서 0.5 m 안이면 벽 물체로, 아니면 바닥 물체로 봅니다. Qt 상세 패널의 **Mount**에서 바꿀 수 있습니다.
     - 벽 물체는 컨벤션의 **Walls** 패턴(기본 `SM_STR_*_Wall*`) 메시 중 0.5 m 안에서 가장 가까운 벽에 닿는 옆면을 씁니다. 근처에 벽이 없으면 아무 옆면 중심이나 통과입니다.
     - **Fix**는 원점을 그 면 중심으로 옮깁니다. 메시와 자식은 제자리에 있고, 같은 데이터를 쓰는 인스턴스도 함께 옮겨집니다.
   - **직접 지정:** Qt 시트에서 항목을 고르면 미리보기에 바운딩박스와 스냅 포인트 27개(꼭짓점, 모서리 중점, 면 중심, 박스 중심)가 보입니다. 점에 커서를 올리면 주황색으로 강조되고, 클릭하면 원점이 그 점으로 옮겨집니다. 초록 점은 지금 원점, 파란 점선 원은 mount 규칙이 원하는 위치입니다. 박스 뒤에 가려진 점은 흐리게 그려지고, 겹치면 보이는 점이 우선입니다.
     - 직접 지정한 원점은 메시 데이터의 커스텀 프로퍼티 `origin_manual`로 표시되어 인스턴스끼리 공유하고, mount 규칙 검사에서 빠져 항상 통과입니다. 상세 패널(또는 Blender 패널)의 **Back to Auto**로 다시 규칙 검사를 받게 합니다. 원점은 그대로 있고, Fix를 눌러야 규칙 위치로 옮겨집니다.
   - **현재대로 유지(Keep As Is):** 원점을 이미 원하는 곳에 잡아 뒀는데 규칙이 경고하면, 상세 패널의 **Keep As Is**로 지금 위치를 그대로 인정합니다. 아무것도 움직이지 않고, 스냅 포인트가 아닌 위치도 됩니다. 직접 지정과 같이 `origin_manual`로 표시되고 **Back to Auto**로 되돌립니다. Qt 시트 아래 **Keep Selected As Is**로 선택한 여러 줄을 한 번에 인정할 수 있습니다.
   - 원점을 옮기면 다시 스캔해서 Hierarchy 단계의 바닥 판정에 바로 반영됩니다.

   **Hierarchy 단계:**
   - 컨벤션의 **Floor Planes** 패턴(기본 `SM_STR_*_Floor*`, `*`·`?` 와일드카드, 쉼표로 여러 개)과 이름이 맞는 메시가 바닥 Plane입니다. 맞는 Plane이 없으면 이 단계는 비어 있습니다.
   - 오브젝트는 **원점 바로 아래에 있는 가장 가까운 Plane**에 속합니다. 위에서 봤을 때 원점이 Plane 안에 있어야 하고, 위층 Plane이 있으면 그 아래 천장 물체는 아래층에 속합니다. 그래서 원점이 규칙에 맞지 않는 오브젝트는 "Origin 단계에서 먼저 고치라"는 경고만 뜨고 묶지 않습니다.
   - 자기 지오메트리가 없는 오브젝트(Empty 등)는 원점 규칙 대신, 원점이 자식들의 바닥 면적 밖에 있는지만 봅니다.
   - 벽 메시는 공간에 넣지 않고, 이 단계에 따로 한 줄씩 나와 `ifc_class`가 없으면 **Set**으로 `IfcWall`을 넣습니다.
   - **Group**은 Plane마다 `SPC_<Plane 이름>` Empty를 만들고(`ifc_class = IfcSpace`, 예: `SM_STR_Living01_Floor` → `SPC_Living01`), Plane과 그 위 오브젝트를 넣습니다. `ifc_class`가 없는 Plane에는 `IfcSlab`을 넣어서, Objects 단계에서 분류 코드 `STR`과 맞게 됩니다(벽의 `IfcWall`도 `STR`). 위치는 그대로이고, 이미 부모가 있는 오브젝트는 최상위만 옮깁니다. Plane에 부모(예: 층)가 있으면 Empty가 그 자리를 이어받습니다.
   - 모두 경고라서 다음 단계로 넘어가는 것을 막지 않습니다.

   **Front 단계:**
   - 컨벤션의 **Front Axis**(기본 `-Y`, Blender Front 뷰 쪽)가 모든 모델의 전면 방향입니다.
   - Qt 시트에서 항목을 고르면 미리보기에 로컬 바운딩박스가 보입니다. 면(옆면·윗면·아랫면)에 커서를 올리면 그 면이 강조되고, 클릭하면 그 면이 전면이 됩니다. 클릭 뒤에는 전면이 정해지지 않은 다음 모델로 넘어갑니다. 드래그는 지금처럼 회전입니다. 상세 패널의 `+X / -X / +Y / -Y / +Z / -Z` 버튼으로도 정할 수 있습니다.
   - 메시를 원점 기준으로 90° 단위로 돌리고 오브젝트는 반대로 돌려서, 화면에서는 아무것도 움직이지 않고 로컬 축만 맞춰집니다. 옆면을 고르면 Z축으로 돌리고, 윗면·아랫면을 고르면(누워서 만들어진 모델) 메시를 세웁니다. 세울 때는 원점을 상자의 같은 스냅 포인트로 옮겨(아랫면 중심은 계속 아랫면 중심) 원점 규칙도 그대로 지켜집니다. 같은 메시를 쓰는 인스턴스와 자식도 제자리에 있습니다.
   - 정한 축은 메시 데이터의 커스텀 프로퍼티 `front_axis`에 남습니다. 인스턴스끼리 공유하고, 나중에 Front Axis를 바꾸면 경고가 뜨고 **Fix**로 새 축에 맞게 다시 돌립니다.
   - 메시만 검사합니다. Curve·Light·Empty·Camera 같은 오브젝트는 전면이 의미가 없어 이 단계에 나오지 않습니다(Curve 등 지오메트리가 있는 오브젝트의 원점은 Origin 단계에서 계속 검사).
   - 전면이 정해지지 않은 모델은 경고입니다. 일괄 적용은 사람이 고를 필요가 없는 경우만 고칩니다: 축이 바뀐 경우, 그리고 `mount = wall`인 물체의 벽 반대쪽 면(미리보기에 파란 점선 "Suggested"로 표시).
   - 전면이 상관없는 모델(둥근 테이블, 화분, 대칭 조명 등)은 **Keep As Is**(현재대로 유지)로 그대로 넘어갑니다. 메시는 돌리지 않고 `front_axis`에 `ANY`가 남아, Front Axis를 바꿔도 경고가 뜨지 않습니다. 나중에 면을 고르면 그 면이 전면이 됩니다. 시트의 **Keep Selected As Is**로 여러 개를 한 번에 할 수도 있습니다.

   **GUID 자동 부여:** 모든 단계에 오류가 하나도 없게 되면(경고는 상관없음), 스캔한 범위의 모든 오브젝트에 IFC GlobalId(22자, 예: `2gV0AbYWD1ZvEqm3b5x$Ax`)를 커스텀 프로퍼티 `ifc_guid`로 넣습니다. Scan, 일괄 적용, Export USDZ 때, 그리고 Qt 시트에서는 수정할 때마다 확인합니다.
   - 이미 `ifc_guid`가 있으면 바꾸지 않습니다(다른 시스템이 참조할 수 있으므로).
   - Shift+D 복제로 같은 GUID가 여러 오브젝트에 있으면 이름순 첫 번째만 유지하고 나머지에는 새로 넣습니다. 스캔 범위 밖 오브젝트가 가진 GUID와 겹쳐도 새로 넣습니다.
   - Qt 시트에서 실행 취소(Ctrl+Z)로 GUID 부여를 되돌리면, 바로 다시 부여하지 않고 다음 작업 때 부여합니다(redo 기록을 지우지 않도록).

   **인스턴스:** 같은 데이터를 공유하는 오브젝트(Alt+D 복제)는 Scale·Origin·Front·Objects 단계에서 한 줄로 묶여 `▸ 이름 ×3`으로 보입니다(Qt 시트). ▸를 누르면 펼쳐지고, 접힌 줄은 그룹 안 가장 나쁜 상태를 보여 줍니다. 메시·머티리얼은 데이터가 하나라서 한 번만 검사되고, 이름과 오브젝트 커스텀 프로퍼티는 오브젝트마다 다를 수 있어 따로 검사합니다. 메시 데이터의 커스텀 프로퍼티는 인스턴스끼리 항상 같습니다.

   단계 탭의 아이콘이 상태(오류 / 경고 / 통과)를 보여 주고, 현재 단계에 오류가 없으면 **Next:** 버튼으로 다음 단계로 넘어갑니다.
2. 시트: `이름 | 첫 번째 문제 | 제안 이름`. 이름은 시트에서 바로 수정할 수 있고, 상태는 입력하는 즉시 다시 검사됩니다.
3. 항목을 클릭하거나 ◀ ▶ / **Next Issue**로 이동하면:
   - 오브젝트 → 선택 후 View Selected
   - 머티리얼 → 사용하는 오브젝트를 선택해 View Selected, 해당 슬롯 활성화, Shader Editor에 노드 트리 표시 (Shader Editor가 없으면 3D View를 분할해 엽니다)
   - 텍스처 → 위와 같고, Image Texture 노드를 선택해 화면 중앙에 맞춥니다.
4. 하단 상세 박스에서 문제 목록과 기대 형식(`T_<PascalCase>_N`)을 확인하고 **Apply**로 제안 이름을 적용합니다. **Apply All Visible Suggestions**는 현재 필터에 보이는 항목을 한 번에 바꿉니다 (Ctrl+Z로 되돌릴 수 있음).
5. 필터: 단계 탭, Issues Only, 리스트 이름 검색.
   - **Isolate:** 켜면 선택한 항목만 원래대로 보이고, 나머지 오브젝트는 반투명 고스트로 그려집니다(Material Preview 기준). 오른쪽 **Ghost** 슬라이더로 고스트의 불투명도를 조절합니다.
     - 오브젝트 항목이면 그 오브젝트만 원래대로 보입니다.
     - 머티리얼·텍스처·Flatten 항목이면 그 머티리얼이 칠해진 면만 원래대로 보입니다. 같은 오브젝트의 다른 머티리얼도 고스트가 됩니다.

     메시와 머티리얼은 건드리지 않습니다. 다른 오브젝트의 슬롯 연결을 잠시 Object로 바꿔 고스트 머티리얼을 끼울 뿐입니다. 끄면 원래대로 돌아오고, 저장할 때는 잠시 원래대로 되돌린 상태로 저장했다가 다시 켭니다. Scan과 내보내기(USDZ, Objects CSV)도 원래 머티리얼을 기준으로 동작하며, 파일을 열면 Isolate는 꺼진 상태로 시작합니다.
   - **Hide Done:** 켜면 모든 단계를 통과한 모델을 뷰에서 숨겨 남은 작업만 볼 수 있습니다. 모델 자신의 항목과 그 머티리얼·텍스처가 모두 통과(경고 없음)해야 완료로 봅니다. 선택한 항목은 완료여도 계속 보이고, 조명·카메라·Empty는 숨기지 않습니다. 직접 숨긴 오브젝트는 그대로 두며, 저장·Scan·내보내기에는 영향이 없습니다.
6. **별도 창:** Scan 옆 창 아이콘을 누르면 시트가 크기를 바꿀 수 있는 별도 창(Properties 편집기의 Scene 탭)에 열립니다. 창이 넓으면 Info 열(타입·`ifc_class`·텍스처 용도)이 추가됩니다. 이 창에서 항목을 클릭해도 View Selected와 Shader Editor 표시는 메인 창에서 일어납니다.
7. **Objects CSV:** 범위 안 오브젝트를 계층 순서대로 내보냅니다. 열은 이름, Blender 타입, `ifc_class`·`ifc_type`·`ifc_guid`·`device_id`, 부모, 소속 Building·Storey·Space, 계층 경로, 월드 위치·크기(m), 머티리얼, Collection, 숨김 여부이고, 그 밖의 커스텀 프로퍼티는 열로 추가됩니다. **Sheet CSV**는 린트 결과(문제·제안 이름)를 내보냅니다.

## Qt 시트 창

사이드바의 **Asset Linter 열기**를 누르면 Blender 위에 붙어 있는 별도 Qt 창이 열립니다. PySide6와 [blender-qt](https://pypi.org/project/blender-qt/)가 필요하며 패키지에 들어 있습니다. 위쪽 **이름 규칙** 버튼은 오른쪽 칸을 규칙 설정과 프리셋 저장·불러오기로 바꾸고, **Objects CSV**·**Sheet CSV**는 파일로 내보냅니다. 이 창에서는 열 정렬(기본: 오류 먼저), 열 너비 조절, 문제 필터, 이름 검색, 여러 행 선택 후 일괄 적용, 이름 셀 더블클릭 편집을 할 수 있습니다. 행을 선택하면 메인 창에서 View Selected와 Shader Editor 표시가 일어납니다.

창은 세 칸으로 나뉩니다. 칸 사이 경계를 끌어 너비를 바꿀 수 있습니다.

| 칸 | 내용 |
|---|---|
| **왼쪽: 리스트** | Scope·Scan, 단계 탭, 이름 검색, Issues only, 리스트 아래 일괄 적용 / Export USDZ 버튼. **Detailed**(Type·Status·Issue·Suggestion·Info 열)와 **Simple**(상태 점 + 이름) 두 가지 보기 |
| **가운데: 3D 미리보기** | 선택한 항목을 비추는 미리보기 (Origin 단계에서는 스냅 포인트를 클릭해 원점 지정, Front 단계에서는 면을 클릭해 전면 지정). 드래그로 회전, Shift+드래그·가운데 버튼으로 이동, 휠로 확대, 더블클릭 또는 **Frame**으로 다시 맞춤. Material Preview / Solid, Overlays, **Isolate**와 고스트 불투명도 슬라이더(패널의 Isolate와 같은 설정) |
| **오른쪽: 상세** | 이름 입력, 제안 이름 Apply, 기대 형식, 문제 목록, 텍스처 Usage 변경, Export 단계 항목의 내보내기 판정과 **Show Node**, 기본 정보(오브젝트: 타입·부모·Collection·위치·회전·크기·메시·머티리얼 슬롯 / 머티리얼: 사용 오브젝트·텍스처·노드 수 / 텍스처: 해상도·색공간·파일·Packed), 커스텀 프로퍼티 보기·수정·추가·삭제 |

메시가 없는 오브젝트(Empty, Armature, Light, Camera)는 오버레이로만 그려집니다. 그래서 이런 항목을 볼 때는 그리드 같은 나머지 오버레이는 끄고, 이 오브젝트들과 선택 외곽선만 켜서 그립니다. Empty는 자식 계층 전체를, Armature는 본과 그것이 변형하는 메시를 함께 비춥니다. Isolate도 같은 범위를 원래대로 보여 줍니다.

다른 오브젝트에 가려질 때를 위한 장치가 두 가지 있습니다.
- **앞에 그리기:** Empty·Armature·Light·Camera는 메시 안이나 뒤에 있어도 메시 위에 그립니다. 그리는 순간에만 In Front를 켰다가 끕니다.

남은 경우는 Isolate로 주변을 반투명하게 만들어 해결합니다.

미리보기는 Blender가 메인 창의 3D View 설정을 빌려 화면 밖에서 그린 이미지입니다. 그래서 메인 창에 3D View가 하나는 있어야 합니다. 셰이딩과 Overlays는 그리는 순간에만 바꾸고 바로 되돌리므로 메인 3D View의 설정은 바뀌지 않습니다.

패널과 같은 **Geometry → Origin → Hierarchy → Front → Objects → Materials → Export** 단계 탭이 있고, 패널과 서로 동기화됩니다. 이름이나 커스텀 프로퍼티를 직접 입력하고 Enter를 누르면(표의 이름 칸, 상세 패널 모두) 다시 스캔하고, 같은 단계와 같은 항목에 그대로 머뭅니다. 머티리얼을 고르면 상세 패널의 **Name Builder**에서 Shared/Unique, Type, MaterialName, Color(색 견본), 분류, AssetName(이 재질을 쓰는 오브젝트에서 제안), Part, Variant를 목록에서 골라 이름을 조립하고 **Apply**로 적용합니다. Prm/Tex는 셰이더를 보고 자동으로 정해지고, 이미 있는 이름이면 Apply가 막힙니다. Type·Material Name·Color 옆의 **＋**로 목록에 없는 항목을 컨벤션에 추가할 수 있습니다(Convention.md 1절). 이미 있는 머티리얼과 거의 같은 머티리얼(출력에 연결된 셰이더 구성·연결·텍스처가 같고, 색은 화면상 약 3%, 다른 값은 0.05 또는 5% 이내. 연결되지 않은 노드는 보지 않고, glTF처럼 파일에 포함된(packed) 텍스처는 이름이 아니라 내용으로 비교)이면 Info 열에 `alike <이름>`이 붙고, 상세 패널의 **Alike Materials**(비슷한 머티리얼)에 후보가 나옵니다. 컨벤션에 맞는 이름이 먼저 나옵니다. **Use Instead**(대신 사용)를 누르면 이 머티리얼을 쓰던 모든 오브젝트(인스턴스 포함)가 기존 머티리얼을 쓰고, 아무도 안 쓰게 된 사본은 삭제됩니다. 이름을 새로 지을 필요가 없어지고, Ctrl+Z로 되돌릴 수 있습니다. Blender 패널에서도 가장 가까운 후보 하나를 같은 버튼으로 쓸 수 있습니다. 비슷하지 않더라도 **Use an Existing Material**(기존 머티리얼 사용)에서 이 파일의 머티리얼 중 이름이 컨벤션에 맞는 것만 모은 목록에서 골라(입력해서 좁힐 수 있음) 같은 방식으로 바꿔 쓸 수 있습니다. Blender 패널에서는 **Use an Existing Material...** 버튼이 검색 팝업을 엽니다. 경고가 아니라 선택지라서, 일부러 따로 둔 머티리얼은 그대로 두면 됩니다. 문제가 있었다가 고쳐진 항목은 표에서 **초록 배경**으로 남아, 창을 닫을 때까지 무엇을 고쳤는지 볼 수 있습니다(다시 스캔하거나 단계를 오가도 유지). 단계를 통과하면 **Next** 버튼이 나오고, Export 단계에서는 아래 버튼이 **Export USDZ…**로 바뀝니다. 누르면 Blender 파일 브라우저가 가려지지 않도록 시트 창이 잠시 숨었다가, 브라우저를 닫으면(저장·취소 모두) 그대로 다시 나타납니다.

창 크기와 글자는 Blender의 UI 배율(OS 디스플레이 배율 × Resolution Scale)을 따라갑니다. 예를 들어 4K 모니터에서 Windows 150%이면 1.5배로 그립니다. 배율은 창을 처음 열 때 정해지므로, Resolution Scale을 바꾸면 Blender를 다시 시작해야 Qt 창에 반영됩니다.

라이브러리는 Blender Python으로 프로젝트의 `.qtlibs` 폴더에 설치합니다 (약 350MB, Blender 설치 폴더는 건드리지 않음):

```bash
/Applications/Blender.app/Contents/Resources/5.1/python/bin/python3.13 -m pip install --target .qtlibs --no-deps PySide6-Essentials==6.12.0 shiboken6==6.12.0 blender-qt==0.4.2 QDarkStyle==3.2.3 QtPy==2.4.3
```

[QDarkStyleSheet](https://github.com/ColinDuquesnoy/QDarkStyleSheet)(MIT)가 설치되어 있으면 시트 창에 다크 테마가 적용되고, 없으면 Blender 테마 색만 씁니다.

`examples/open_with_linter.py`로 열면 `.qtlibs`가 자동으로 경로에 추가됩니다. Blender 5.1 / macOS(Apple Silicon)에서 확인했고, blender-qt 0.4.2의 macOS 창 붙이기 버그와 Qt 6.12의 정렬·필터 프록시 크래시는 `asset_linter/qt_sheet.py`, `qt_sheet_ui.py`에서 우회합니다.

## Flatten 검사와 USDZ 내보내기 (Export 단계)

Blender의 USD 내보내기는 Principled BSDF 입력마다 Image Texture만 따라갑니다. 그 사이의 다른 노드는 **경고 없이 건너뛰고 원본 이미지(또는 기본값)를 씁니다**. 그래서 Hue/Saturation/Value 같은 색 조정은 USDZ에서 사라집니다. Export 단계는 이런 머티리얼을 내보내기 전에 찾아냅니다. 아래 규칙은 Blender 5.1의 내보내기 결과를 USD로 다시 읽어 확인한 것입니다.

| 판정 | 노드 구성 |
|---|---|
| 통과 (Flat) | Image Texture → BSDF 입력. Reroute, Normal Map(Normal), Separate Color RGB(채널), Mapping·UV Map(텍스처 좌표) 경유 |
| 경고: **내보낼 때 구움** | UV로 읽는 텍스처(이미지, UV 좌표의 절차적 텍스처)에 아래 노드만 거친 경우: Hue/Sat/Val, Bright/Contrast, Gamma, Invert, RGB Curves, Color Ramp, RGB to BW, Map Range, Math, Clamp, Float Curve, Mix(고정 색 또는 같은 UV의 다른 텍스처와 섞기), Separate/Combine Color, RGB/Value |
| 경고: **부정확하게 나감** | Generated·Object 좌표의 절차적 텍스처(Vector가 비어 있으면 Generated): 오브젝트 UV 굽기가 필요함 (아직 지원 안 함) |
| 경고: **부정확하게 나감** | 형태·시점·조명에 따라 정해지는 입력(Geometry, Ambient Occlusion, Fresnel, Layer Weight, Light Path, Object Info, Color Attribute 등), Shader to RGB, 노드 그룹, 서로 다른 UV·Mapping의 텍스처를 섞은 경우 |
| 경고: **부정확하게 나감** | Bump: 높이 텍스처가 노멀 맵 자리에 그대로 들어감 |
| 경고 | Principled가 아닌 BSDF·Mix Shader(근사치로 변환), 내보내지 않는 입력(Subsurface 등), Displacement |

Export 단계에는 오류가 없습니다. 위 경우 모두 내보낼 수는 있고, 결과가 Blender에서 보는 것과 다를 수 있을 뿐입니다. 시트 메시지로 구분합니다. "baked into a texture on export"는 구워져서 정확히 나오는 경우이고, "dropped on export (이유)"는 부정확하게 나오는 경우입니다.

### 내보낼 때 굽기

**Export USDZ**는 "내보낼 때 구움"으로 판정된 입력을 Cycles로 굽습니다.

- **굽는 방법:** 0~1 UV를 가진 평면에서 노드 체인을 계산합니다. 해상도는 원본 이미지와 같고, 절차적 텍스처만 있으면 2K입니다. 원본과의 차이는 0/255에서 1/255 사이입니다.
- **연결:** 머티리얼 사본에서 구운 이미지를 같은 입력에 연결하고, 원래 Mapping을 그대로 다시 연결합니다. Normal Map이나 Separate Color 앞에서 구운 경우에는 그 노드를 그대로 둡니다.
- **이미지 이름:** 텍스처 컨벤션을 따릅니다(예: `M_Wood` → `T_Wood_D`). 같은 이름이 이미 있으면 `_01`을 붙입니다.
- **원본 보존:** 구운 이미지는 **USDZ 안에만** 들어갑니다. 내보내기가 끝나면 사본 머티리얼, 구운 이미지, 굽기용 평면, 임시 PNG를 모두 지우고 원래 머티리얼로 되돌립니다. `.blend`는 바뀌지 않습니다.

내보내지는 입력: Base Color, Roughness, Metallic, Normal, Alpha, IOR, Coat Weight, Coat Roughness, Specular IOR Level, Emission Color(Emission Strength가 0보다 클 때).

항목을 고르면 Shader Editor에서 문제가 된 노드를 선택해 보여 줍니다. Export 단계 아래 **Export USDZ**는 다시 스캔한 뒤 Geometry 단계나 Objects·Materials 단계(이름)에 오류가 남아 있으면 내보내지 않습니다. 파일 브라우저에서 **Export Anyway**를 켜면 그래도 내보냅니다. 파일 브라우저 오른쪽의 **Limit to**에서 **Selected Objects**·**Visible Objects**를 켜면 그 오브젝트만 내보냅니다(둘 다 켜면 둘 다 맞는 것만). 기본은 둘 다 꺼져 있어 장면의 오브젝트를 전부 내보냅니다. Blender의 USD 내보내기는 Selected만 지원해서, Visible은 내보내는 동안만 해당 오브젝트를 선택했다가 원래 선택으로 되돌립니다. 숨긴 오브젝트는 Blender에서 선택할 수 없어 Selected에도 들어가지 않습니다. **Include**의 **IFC Properties**(기본 켜짐)는 `ifc_*` 커스텀 프로퍼티(`ifc_class`·`ifc_type`·`ifc_guid`)를 USDZ의 user properties(`userProperties:ifc_class` 등)로 넣을지 정합니다. 끄면 이 키들만 빠지고 `device_id` 같은 다른 커스텀 프로퍼티는 그대로 나갑니다. 애드온 작업용 표시(`mount`, 메시 데이터의 `front_axis`·`origin_manual`·`normals_kept`)는 항상 빠집니다. 빼는 키는 내보내는 동안만 지웠다가 끝나면 되돌리므로 Blender 파일에는 그대로 남습니다.

## 언어

Preferences → Add-ons → Asset Linter의 **Language**에서 English / 한국어를 고릅니다. 버튼·라벨·툴팁·문제 설명·상태 메시지가 바뀌고, 열려 있는 Qt 시트 창은 그 자리에서 새 언어로 다시 열립니다. 이름과 이름 규칙(접두사, 분류·재질 코드, `<Color>` 같은 형식, 제안 이름)은 언어와 관계없이 항상 영어입니다.

## 컨벤션 (Naming Convention 하위 패널)

| 대상 | 기본 규칙 |
|---|---|
| 오브젝트 | 메시: `<타입>_<분류>_<이름><번호>[_<부위>]` (예: `SM_FUR_Chair01`, `SM_STR_Room01_Wall`, `SM_APP_AirPurifier01`). 분류 코드(`STR`·`OPN`·`FUR`·`APP`·`LIT`·`ELE`·`HVC`·`PLB`·`SNS`·`FIR`·`SGN`·`ETC`)는 `ifc_class`를 따릅니다. Light 오브젝트: `LGT_<종류>_<조명기구 이름>` (`SM_LIT_LightBulb01`의 자식 `LGT_Point_LightBulb01`, Sun만 단독 `LGT_Sun_Main01`). 다른 타입: `<타입>_<이름><번호>` (`CAM_Main01`). 번호는 필수이고 자릿수는 **Number Digits**(기본 2, 정확히 그 자릿수)로 정합니다. 공간 계층의 번호는 의미 있는 숫자라 자릿수를 검사하지 않습니다. `SPC_`는 번호가 없어도 되고(`SPC_Entrance`), `SITE_`·`BLDG_`는 번호만(`BLDG_01`), `LV_`는 층 표기(`LV_B1F`, `LV_RF`)도 됩니다. `ifc_class`가 없는 Empty도 접두사로 공간 계층으로 인식하며, Apply는 이름을 바꾸지 않고 맞는 `ifc_class`만 넣습니다. Alt+D 인스턴스의 `.001`은 허용합니다. 자세한 규칙은 Convention.md 1·5절 |
| 머티리얼 | Shared `M_<Type>_<MaterialName>_<Color>_<NN>_<Prm|Tex>` (예: `M_Met_Painted_Yel_01_Prm`), Unique `M_<분류>_<AssetName>_<Part>_<NN>_<Prm|Tex>` (예: `M_FUR_Chair01_Seat_01_Tex`, AssetName은 오브젝트 하나만 쓰면 번호까지 포함, 인스턴스·복제본 여러 개가 같이 쓰면 번호 없이). Prm/Tex는 셰이더의 이미지 텍스처 유무로 자동 판정. `MI_`는 Blender에서 쓰지 않음 |
| 텍스처 | 머티리얼 이름의 `M_`→`T_`, Property→MapType (예: `T_Met_Painted_Yel_01_BC`). MapType은 셰이더 연결로 판별(`BC` `N` `M` `R` `ORM` `MRA` `E` `A` `SSS` `CC` `TR` `H` `S`). 파일 이름이 이미지 이름과 같은지, Pack 여부, `03_Textures`·`textures` 폴더 안인지도 검사. 파일 이름이 다르면 **Copy File as Named**(이름대로 파일 복사)나 Apply로 같은 폴더에 이미지 이름으로 복사해 그 파일을 씁니다. 원본은 다른 .blend를 위해 남기고(직접 삭제), 같은 이름의 다른 파일은 덮어쓰지 않으며, 디스크 복사는 Ctrl+Z로 되돌려지지 않습니다 |

텍스처 용도는 노드 연결을 따라가 자동 감지합니다 (Principled BSDF 입력, Normal Map, Bump, Displacement 등). 여러 채널에 쓰이면 Packed로 보고, Separate Color에서 Metallic이 어느 채널인지로 `ORM`/`MRA`를 가립니다. 감지가 틀리면 상세 박스의 **Usage**에서 직접 바꿀 수 있습니다.

머티리얼 **Structured Names**를 끄면 이전 방식(`M_`/`T_` + PascalCase + 아래 용도 접미사)으로 검사합니다.

| 용도 | 접미사 | 용도 | 접미사 |
|---|---|---|---|
| Base Color | `_D` | Emission | `_E` |
| Normal | `_N` | Alpha | `_A` |
| Roughness | `_R` | Height | `_H` |
| Metallic | `_M` | Packed | `_ORM` |
| Specular | `_S` | | |

공통 검사: 한글 등 비ASCII 문자, 공백, 허용되지 않는 문자, Blender 자동 번호(`.001`, 인스턴스는 제외), 텍스처 이름의 파일 확장자, 최대 길이, 대상별 선택 정규식.

제안 이름은 기존 이름에서 알 수 있는 것을 살려 규칙대로 다시 조립합니다. 머티리얼은 이름의 단어(`wood` → `Wod`, `red` → `Red`)와 셰이더 색상으로 Type·Color를 추정하고, Type을 알 수 없으면 쓰는 오브젝트의 분류로 Unique 이름을 만듭니다(둘 다 안 되면 제안 없음). 텍스처는 머티리얼 이름 + 셰이더에서 판별한 MapType입니다. 예: `wood_oak` → `M_Wod_Raw_Brn_01_Prm`, `wood_floor_nor_4k.png` → `T_Wod_Polished_Brn_01_N`.

컨벤션은 씬에 저장되고, **Save / Load Convention**으로 JSON 파일로 팀과 공유할 수 있습니다. **Export Sheet (CSV)**로 결과를 내보낼 수 있습니다.

## 테스트

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tests/run_tests.py
```
