# Convention 설계 가이드

Asset Linter가 검사하는 **이름 규칙(컨벤션)**을 팀에서 설계하고 공유하는 방법을 정리한 문서입니다. 이 문서의 항목을 하나씩 정하면 그대로 컨벤션 프리셋(JSON)이 됩니다.

- 컨벤션은 `.blend` 파일의 **씬에 저장**됩니다.
- 팀과 공유할 때는 **Naming Convention 패널 → Save Convention**으로 JSON 파일을 만들고, 다른 사람은 **Load Convention**으로 불러옵니다.
- 아파트 디지털 트윈용 공간 계층·분류 규칙은 별도 문서 "아파트 디지털 트윈 에셋 컨벤션"을 따릅니다. 이 문서는 그 규칙을 린터 설정으로 옮기는 방법까지 다룹니다.

---

## 1. 이름의 구조

모든 이름은 세 부분으로 나눠 검사합니다.

```
<접두사><본문><접미사>
  T_   WoodFloor   _N
```

| 부분 | 역할 | 정하는 곳 |
|---|---|---|
| 접두사 | 무엇인지 (오브젝트 종류, 머티리얼, 텍스처, IFC 클래스) | 대상별 `prefix_*` |
| 본문 | 고유한 이름. 대소문자 규칙(Case)으로 검사 | 대상별 `*_case` |
| 접미사 | 텍스처의 용도 (Base Color, Normal …) | `suffix_*` (텍스처만) |

본문 안에서 단어를 `_`로 나눌 수 있고, 같은 이름이 여러 개면 두 자리 번호 `_01`, `_02`를 붙입니다.
예: `SM_Chair_01`, `LT_Living_Main`, `T_WoodOak_ORM`

---

## 2. 설계 순서 (체크리스트)

1. [ ] **대상 범위**: 오브젝트, 머티리얼, 텍스처 중 무엇을 검사할지 정합니다. 검사하지 않을 대상은 접두사를 비우고 Case를 `Any`로 두면 사실상 검사가 꺼집니다.
2. [ ] **공통 규칙**: 최대 길이, 영문만 허용할지, `.001` 자동 번호를 금지할지 정합니다.
3. [ ] **오브젝트 접두사**: 오브젝트 타입별(메시, 아마추어, 라이트 …) 접두사를 정합니다. IFC 클래스를 쓰는 프로젝트라면 5절을 먼저 봅니다.
4. [ ] **머티리얼 접두사와 Case**를 정합니다.
5. [ ] **텍스처 접두사, 용도 접미사**를 정합니다. 엔진(Unreal, Unity 등)이나 셰이더 파이프라인이 기대하는 접미사와 맞춥니다.
6. [ ] **본문 Case**를 대상별로 정합니다.
7. [ ] 필요하면 **정규식(Regex)**으로 추가 규칙을 겁니다.
8. [ ] 예시 파일로 검사해 보고(8절), 문제없으면 JSON으로 저장해 공유합니다.

---

## 3. 설정 항목 레퍼런스

JSON 키 이름은 Save Convention으로 저장되는 파일의 키와 같습니다.

### 3.1 공통

| JSON 키 | 기본값 | 설명 |
|---|---|---|
| `max_length` | `64` | 이름 최대 길이. `0`이면 제한 없음 |
| `ascii_only` | `true` | 한글 등 영문이 아닌 문자를 오류로 처리 |
| `forbid_numbered` | `true` | Blender가 자동으로 붙이는 `.001`을 경고로 처리 |

공백과 `-`, `.` 같은 기호는 설정과 관계없이 항상 오류입니다. 허용되는 문자는 영문, 숫자, `_`뿐입니다.

### 3.2 오브젝트

| JSON 키 | 기본값 | 적용 대상 |
|---|---|---|
| `object_case` | `PASCAL` | 본문 Case |
| `prefix_mesh` | `SM_` | 일반 메시 (스태틱 메시) |
| `prefix_skinned` | `SK_` | 아마추어로 변형되는 메시 (Armature 모디파이어 또는 아마추어 부모) |
| `prefix_armature` | `SKEL_` | 아마추어 |
| `prefix_light` | `LGT_` | 라이트 |
| `prefix_camera` | `CAM_` | 카메라 |
| `prefix_empty` | (없음) | Empty |
| `prefix_curve` | (없음) | 커브 |
| `prefix_other` | (없음) | 그 밖의 타입 |
| `object_pattern` | (없음) | 추가 정규식 (6절) |

### 3.3 머티리얼

| JSON 키 | 기본값 | 설명 |
|---|---|---|
| `material_case` | `PASCAL` | 본문 Case |
| `prefix_material` | `M_` | 접두사 |
| `material_pattern` | (없음) | 추가 정규식 |

Grease Pencil 머티리얼과 다른 파일에서 링크한 머티리얼은 검사하지 않습니다.

### 3.4 텍스처

텍스처는 셰이더의 Image Texture 노드가 쓰는 **이미지 데이터 이름**을 검사합니다. 디스크의 파일 이름은 바꾸지 않습니다.

| JSON 키 | 기본값 | 설명 |
|---|---|---|
| `texture_case` | `PASCAL` | 본문 Case |
| `prefix_texture` | `T_` | 접두사 |
| `texture_require_suffix` | `true` | 용도 접미사를 요구할지 |
| `suffix_base_color` | `_D` | Base Color (Diffuse/Albedo) |
| `suffix_normal` | `_N` | Normal |
| `suffix_roughness` | `_R` | Roughness |
| `suffix_metallic` | `_M` | Metallic |
| `suffix_specular` | `_S` | Specular |
| `suffix_emission` | `_E` | Emission |
| `suffix_alpha` | `_A` | Alpha (Opacity) |
| `suffix_height` | `_H` | Height (Bump, Displacement) |
| `suffix_packed` | `_ORM` | 한 이미지의 채널을 여러 용도로 나눠 쓰는 경우 |
| `texture_pattern` | (없음) | 추가 정규식 |

**용도는 셰이더 연결로 자동 판별합니다.**

| 연결 위치 | 판별 결과 |
|---|---|
| Principled BSDF의 Base Color / Normal / Roughness / Metallic / Specular IOR Level / Emission Color / Alpha | 해당 용도 |
| Normal Map 노드 | Normal |
| Bump 노드의 Height, Displacement 노드, Material Output의 Displacement | Height |
| Separate Color 등을 거쳐 두 가지 이상의 용도로 들어감 | Packed |
| 그 밖의 BSDF의 Color | Base Color |
| 판별할 수 없음 | Unknown (접미사를 요구하지 않음) |

Color Ramp, Mix, Math 같은 중간 노드는 통과해서 따라갑니다. 판별이 틀리면 시트 상세 박스의 **Usage**에서 직접 바꿀 수 있습니다.

---

## 4. 본문 Case

| 값 | 이름 | 통과 예 | 실패 예 |
|---|---|---|---|
| `ANY` | 검사 안 함 | 아무거나 | – |
| `PASCAL` | PascalCase | `WoodenChair`, `WoodenChair_01`, `LOD0` | `woodenChair`, `wooden_chair` |
| `CAMEL` | camelCase | `woodenChair`, `woodenChair_01` | `WoodenChair` |
| `SNAKE` | snake_case | `wooden_chair`, `wooden_chair_01` | `Wooden_Chair` |
| `UPPER_SNAKE` | UPPER_SNAKE | `WOODEN_CHAIR_01` | `Wooden_Chair` |

- Case는 **본문에만** 적용됩니다. 접두사와 접미사는 적힌 그대로(대소문자 구분) 비교합니다.
- PascalCase에서 숫자만 있는 부분(`_01`)과 3글자 이하 대문자 약어(`LOD`, `UV`, `AC`)는 허용됩니다.
- 접두사를 소문자로 쓰는 팀(`sm_`, `t_`)이라면 본문 Case도 `SNAKE`로 맞추는 것이 자연스럽습니다.

---

## 5. IFC 클래스 접두사 (디지털 트윈 프로젝트)

오브젝트에 커스텀 프로퍼티 `ifc_class`가 있으면 **오브젝트 타입보다 클래스 접두사가 우선**합니다. 접두사를 정하는 우선순위는 다음과 같습니다.

```
1. ifc_class 값이 아래 표에 있으면 → 그 클래스의 접두사
2. 아마추어로 변형되는 메시 → prefix_skinned
3. 오브젝트 타입별 접두사 (prefix_mesh, prefix_light …)
```

| 분류 | `ifc_class` | 접두사 |
|---|---|---|
| 프로젝트 / 단지 / 동 / 층 / 공간(세대·실) | `IfcProject` / `IfcSite` / `IfcBuilding` / `IfcBuildingStorey` / `IfcSpace` | `PRJ_` / `SITE_` / `BLDG_` / `LV_` / `SPC_` |
| 벽 / 슬래브 / 마감 / 문 / 창 / 난간 | `IfcWall` / `IfcSlab` / `IfcCovering` / `IfcDoor` / `IfcWindow` / `IfcRailing` | `WAL_` / `SLB_` / `CVR_` / `DR_` / `WIN_` / `RAIL_` |
| 분전반 / 조명 / 스위치 / 콘센트 | `IfcElectricDistributionBoard` / `IfcLightFixture` / `IfcSwitchingDevice` / `IfcOutlet` | `DB_` / `LT_` / `SW_` / `OUT_` |
| 냉난방기 / 보일러 / 온도조절기 / 디퓨저 / 전열교환기 | `IfcUnitaryEquipment` / `IfcBoiler` / `IfcUnitaryControlElement` / `IfcAirTerminal` / `IfcAirToAirHeatRecovery` | `AC_` / `BLR_` / `TC_` / `AT_` / `HRV_` |
| 위생기구 / 밸브 / 센서 / 스프링클러 | `IfcSanitaryTerminal` / `IfcValve` / `IfcSensor` / `IfcFireSuppressionTerminal` | `SAN_` / `VLV_` / `SNS_` / `FS_` |
| 통신기기 / 가전 / 가구 / 기타 | `IfcCommunicationsAppliance` / `IfcElectricAppliance` / `IfcFurniture` / `IfcBuildingElementProxy` | `COM_` / `APP_` / `FUR_` / `SM_` |

> 현재 이 표는 코드(`asset_linter/rules.py`의 `IFC_PREFIXES`)에 고정되어 있고, JSON 프리셋에는 들어가지 않습니다. 클래스를 추가하거나 접두사를 바꾸려면 이 표를 수정해야 합니다.

클래스를 쓰는 프로젝트의 본문은 보통 `<실>_<설명>[_<번호>]` 형식입니다. 예: `LT_Living_Main`, `SNS_Kitchen_Gas`, `WAL_Ext_01`

---

## 6. 정규식(Regex)으로 추가 규칙 걸기

`object_pattern`, `material_pattern`, `texture_pattern`에 정규식을 넣으면, **이름 전체가 그 정규식과 일치**해야 통과합니다(Python `re.fullmatch`). 위의 접두사·Case 검사에 **추가로** 적용됩니다.

| 목적 | 정규식 예 |
|---|---|
| 본문에 반드시 번호 두 자리를 붙임 | `.+_\d{2}` |
| LOD 표기 강제 (`SM_Chair_LOD0`) | `.+_LOD\d` |
| 머티리얼은 재질 단어로 시작 | `M_(Wood|Tile|Metal|Glass|Fabric)\w*` |
| 텍스처 해상도 표기 금지 | `(?!.*\d+[kK]).*` |

정규식이 잘못되면 "Custom pattern is not a valid regex" 오류가 표시됩니다.

---

## 7. 제안 이름이 만들어지는 방식

시트의 Suggestion(제안 이름)은 아래 순서로 만듭니다. 컨벤션을 바꾸면 제안도 그에 맞게 바뀝니다.

1. `.001` 번호와 파일 확장자(`.png`, `.jpg` …)를 뗍니다.
2. 알려진 접두사(모든 `prefix_*`와 IFC 접두사)와, 텍스처라면 알려진 접미사를 뗍니다.
3. 텍스처는 앞뒤의 용도 단어(`diff`, `albedo`, `nor`, `rough`, `orm`, `4k` …)를 뗍니다.
4. 남은 단어를 Case 규칙대로 다시 붙이고, 올바른 접두사·접미사를 붙입니다.
5. 같은 이름이 이미 있으면 `_01`, `_02`를 붙입니다.
6. 한글처럼 영문으로 바꿀 수 없는 이름은 메시 데이터 이름이나 파일 이름으로 대신합니다. 이 경우 **제안을 그대로 쓰지 말고 직접 이름을 지어야** 합니다.

예: `wood_floor_nor_gl_4k.png` → `T_WoodFloor_N`, `sm_table.001` → `SM_Table`, `ORM_metal` → `T_Metal_ORM`

---

## 8. 설계 시 주의할 점

- **접두사는 `_`로 끝내세요.** `SM`보다 `SM_`이어야 본문과 경계가 분명하고, 제안 이름에서 정확히 떼어낼 수 있습니다.
- **한 접두사가 다른 접두사의 앞부분이 되지 않게 하세요.** 예를 들어 `S_`와 `SM_`을 함께 쓰면, `SM_Chair`가 `S_`로도 해석되지 않도록 신경 써야 합니다. 겹치지 않는 이름이 안전합니다.
- **텍스처 접미사도 서로 겹치지 않게 하세요.** `_R`(Roughness)과 `_ORM`처럼 끝 글자가 겹쳐도 동작은 하지만, 사람이 읽을 때 헷갈리지 않는지 확인하세요.
- **엔진 쪽 규칙과 맞추세요.** Unreal로 내보낸다면 Unreal 프로젝트의 접두사 규칙과 같아야 임포트 후에도 일관됩니다.
- **영문만 허용(`ascii_only`)은 켜 두는 것을 권장합니다.** 엔진, 버전 관리, CSV 등 외부 도구에서 한글 이름이 깨지는 경우가 많습니다.
- **컨벤션을 바꾸면 기존 파일에서 대량으로 오류가 날 수 있습니다.** 바꾸기 전에 **Sheet CSV**로 현재 상태를 내보내 영향 범위를 확인하세요.

---

## 9. 프리셋 JSON 예시

Save Convention으로 저장되는 기본값 그대로입니다. 필요한 키만 바꿔서 팀 프리셋으로 쓰면 됩니다. 없는 키는 무시되고, 지정하지 않은 키는 현재 값이 유지됩니다.

```json
{
  "max_length": 64,
  "ascii_only": true,
  "forbid_numbered": true,
  "object_case": "PASCAL",
  "prefix_mesh": "SM_",
  "prefix_skinned": "SK_",
  "prefix_armature": "SKEL_",
  "prefix_light": "LGT_",
  "prefix_camera": "CAM_",
  "prefix_empty": "",
  "prefix_curve": "",
  "prefix_other": "",
  "object_pattern": "",
  "material_case": "PASCAL",
  "prefix_material": "M_",
  "material_pattern": "",
  "texture_case": "PASCAL",
  "prefix_texture": "T_",
  "texture_require_suffix": true,
  "suffix_base_color": "_D",
  "suffix_normal": "_N",
  "suffix_roughness": "_R",
  "suffix_metallic": "_M",
  "suffix_specular": "_S",
  "suffix_emission": "_E",
  "suffix_alpha": "_A",
  "suffix_height": "_H",
  "suffix_packed": "_ORM",
  "texture_pattern": ""
}
```

### 다른 스타일 예: 소문자 snake_case 파이프라인

```json
{
  "object_case": "SNAKE",
  "prefix_mesh": "geo_",
  "prefix_skinned": "skn_",
  "prefix_armature": "rig_",
  "material_case": "SNAKE",
  "prefix_material": "mat_",
  "texture_case": "SNAKE",
  "prefix_texture": "tex_",
  "suffix_base_color": "_albedo",
  "suffix_normal": "_normal",
  "suffix_roughness": "_rough",
  "suffix_metallic": "_metal",
  "suffix_packed": "_orm"
}
```

이 프리셋에서는 `geo_wooden_chair_01`, `mat_oak_wood`, `tex_oak_wood_normal`이 통과합니다.

---

## 10. 검증하고 공유하기

1. 컨벤션을 설정한 뒤, 대표적인 에셋 파일을 열고 **Scan**합니다. 컨벤션 값을 바꾸면 시트의 결과는 바로 다시 계산됩니다.
2. 오류가 의도대로 나오는지, 제안 이름이 자연스러운지 확인합니다. 시트의 **Info** 열에서 각 오브젝트의 타입, `ifc_class`, 텍스처 용도를 볼 수 있습니다.
3. **Save Convention**으로 JSON을 저장해서 팀 공유 위치(저장소, 공유 드라이브)에 둡니다. 파일 이름에 버전을 붙이면 좋습니다 (예: `convention_v1.2.json`).
4. 팀원은 **Load Convention**으로 불러옵니다. 컨벤션은 `.blend` 파일마다 저장되므로, 새 파일을 시작할 때마다 불러오거나 템플릿 `.blend`에 미리 넣어 두세요.
5. 컨벤션을 바꿀 때는 무엇이 왜 바뀌었는지 이 문서에 함께 기록하세요.
