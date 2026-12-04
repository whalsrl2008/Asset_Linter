# Convention 설계 가이드

Asset Linter가 검사하는 **이름 규칙(컨벤션)**을 팀에서 설계하고 공유하는 방법을 정리한 문서입니다. 이 문서의 항목을 하나씩 정하면 그대로 컨벤션 프리셋(JSON)이 됩니다.

- 컨벤션은 `.blend` 파일의 **씬에 저장**됩니다.
- 팀과 공유할 때는 **Naming Convention 패널 → Save Convention**으로 JSON 파일을 만들고, 다른 사람은 **Load Convention**으로 불러옵니다.
- 아파트 디지털 트윈용 공간 계층·분류 규칙은 별도 문서 "아파트 디지털 트윈 에셋 컨벤션"을 따릅니다. 이 문서는 그 규칙을 린터 설정으로 옮기는 방법까지 다룹니다.

---

## 지오메트리: 노멀 방향

Geometry 단계는 면이 보이는 쪽을 향하는지 검사합니다. 일반 물체는 바깥쪽, 실내에서 보는 방은 안쪽을 향해야 합니다. Auto는 IfcSpace 또는 다른 오브젝트를 통째로 품은 닫힌 메시를 실내로 추정합니다. 상세 패널의 **Normals**에서 Auto, Outward, Inward를 선택해 기대 방향을 바꿀 수 있습니다. 명시적 선택은 오브젝트의 `normals` 커스텀 프로퍼티에 저장됩니다.

닫힌 메시는 기대 방향과 다른 면을 오류로 표시합니다. 열린 메시는 이웃 면과 반대인 소수 쪽 면을 표시합니다. Fix는 문제가 된 면만 뒤집으며, 메시 데이터를 공유하는 인스턴스에도 반영됩니다. 와이어·바운드 표시 또는 렌더 제외 오브젝트는 검사하지 않습니다. 이 규칙은 이름 컨벤션 프리셋과 별개입니다.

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

머티리얼과 텍스처는 본문 안에서 단어를 `_`로 나눌 수 있습니다. 예: `M_WoodOak`, `T_WoodOak_ORM`

### 오브젝트 이름 (기본: 분류 코드)

오브젝트는 기본으로 다음 구조를 씁니다(`object_categories`, 5절).

```
SM _ FUR _ Chair01            SM _ STR _ Room01 _ Wall
│    │     └ 이름 + 번호      │    │     │        └ 부위 (선택)
│    └ 분류 코드 (대문자 3자)  │    └ 분류  └ 이름 + 번호
└ 에셋 타입
```

- **에셋 타입:** 오브젝트 종류별 접두사(`SM_`, `SK_` …). 메시(`SM_`·`SK_`)만 그 뒤에 분류 코드가 붙습니다.
- **이름 + 번호:** PascalCase 이름에 번호를 붙여 씁니다. 번호 자릿수는 `number_digits`(기본 2)로 정하고 **정확히 그 자릿수**만 허용합니다. 기본이면 `Chair01`은 통과, `Chair1`·`Chair001`은 오류입니다. 오브젝트가 100개를 넘는 큰 프로젝트라면 3으로 올립니다(`Chair001`). 하나뿐이어도 번호를 붙입니다. 위치(방 이름)는 이름에 넣지 않습니다. 어느 공간에 있는지는 Hierarchy(공간 그룹)가 나타냅니다.
- **부위:** 어떤 것에 딸린 부분일 때만 `_` 뒤에 PascalCase로 붙입니다(`_Wall`, `_Floor`, 여럿이면 `_Wall01`).
- **인스턴스:** 메시를 공유하는 Alt+D 인스턴스는 Blender의 `.001`, `.002` 번호를 그대로 둡니다. `SM_FUR_Chair01.001`은 `SM_FUR_Chair01`의 두 번째 인스턴스로 보고 경고하지 않습니다. 인스턴스가 아닌데 `.001`이 붙으면 경고합니다.
- 카메라·아마추어 같은 다른 타입은 분류 코드 없이 `<타입>_<이름><번호>`입니다. 예: `CAM_Main01`
- **조명:** 조명기구 메시와 빛을 내는 Light 오브젝트를 나눕니다.
  ```
  SM_LIT_LightBulb01                 조명기구 메시 (분류 LIT)
  └─ LGT_Point_LightBulb01           Light 오브젝트: LGT_<종류>_<조명기구 이름>
  SM_LIT_TrackLight01
  ├─ LGT_Spot_TrackLight01_01        한 기구에 Light가 여럿이면 뒤에 번호
  └─ LGT_Spot_TrackLight01_02
  LGT_Sun_Main01                     Sun만 조명기구 없이 자체 이름
  ```
  - 종류는 Blender Light 타입을 따릅니다(`Point`, `Spot`, `Area`, `Sun`). 타입과 다르면 오류입니다.
  - Point·Spot·Area는 조명기구(`SM_LIT_`) 메시의 자식이어야 하고, 아니면 경고합니다. 조명기구를 옮기거나 복제하면 빛도 따라갑니다.
  - 제안 이름은 부모 조명기구 이름에서 만듭니다. 조명기구 이름이 아직 규칙에 맞지 않으면 그 제안 이름을 따릅니다.
- 공간 계층(Empty)은 IFC 계층 접두사를 씁니다(`PRJ_` `SITE_` `BLDG_` `LV_` `SPC_`). `ifc_class`가 없어도 Empty 이름의 접두사로 공간 계층으로 인식하고, 경고의 **Apply**가 이름은 그대로 두고 맞는 `ifc_class`를 넣습니다. 번호는 동·층·호수처럼 **의미 있는 숫자**라서 자릿수를 검사하지 않습니다.
  - `SPC_`: 번호 선택. 예: `SPC_Entrance`, `SPC_Kitchen01`, `SPC_Unit1203`
  - `SITE_`, `BLDG_`: `<이름><번호>` 또는 번호만. 예: `SITE_01`, `BLDG_01`, `BLDG_Dong101`
  - `LV_`: `<이름><번호>` 또는 층 표기(`B1F`, `12F`, `RF`). 예: `LV_B1F`, `LV_Floor12`
  - `PRJ_`: `<이름><번호>`. 예: `PRJ_LGHomeRobotPart2`

예: `SM_FUR_Chair01`, `SM_STR_Room01_Wall`, `SM_APP_AirPurifier01`, `SM_LIT_CeilingLamp01`

### 머티리얼 이름 (기본: 구조형)

머티리얼은 두 종류이고, **두 번째 토막**으로 구분합니다(`material_structure`).

```
Shared (공용 재질):  M_<Type>_<MaterialName>_<Color>_<NN>_<Property>     M_Met_Painted_Yel_01_Prm
Unique (전용 재질):  M_<CATEGORY>_<AssetName>_<Part>_<NN>_<Property>     M_FUR_Chair01_Seat_01_Tex
```

- **Shared:** 텍스처가 없거나 여러 에셋이 같이 쓰는 재질입니다. 두 번째 토막이 아래 Type 코드입니다.
- **Unique:** 특정 오브젝트 전용 텍스처가 연결된 재질입니다. 두 번째 토막이 오브젝트 분류 코드(`FUR`, `STR` …, 5절)입니다.
- **Prefix:** Blender에서는 `M_`만 씁니다. `MI_`(Material Instance)는 엔진의 개념이라 Blender에서는 오류입니다.
- **NN (Variant):** 항상 붙입니다. 자릿수는 오브젝트와 같은 `number_digits`(기본 2)입니다. 같은 이름의 재질이 둘이면 Blender가 `.001`을 붙이므로, 표면이 다른 재질은 번호로 구분합니다.
- **Property:** `Prm`은 이미지 텍스처 없이 값만 조절한 재질, `Tex`는 이미지 텍스처가 연결된 재질입니다. **셰이더를 보고 자동 판정**하며, 틀리면 오류이고 Fix로 고칩니다.
- **Unique의 AssetName:** 그 재질을 쓰는 오브젝트 이름에서 접두사·분류만 뺀 것입니다.
  - **오브젝트 하나만 쓰면 번호를 남깁니다**(`SM_FUR_Chair01` → `Chair01`). 전용 재질이 어느 오브젝트의 것인지 이름만 보고 알 수 있게 합니다.
  - **여러 오브젝트가 같이 쓰면 번호를 뺍니다**(`SM_OPN_Door01`, `SM_OPN_Door01.001` … → `Door`). 인스턴스나 같은 모델의 복제본(`Bed01`, `Bed02`)처럼 같은 물건에 쓰는 재질이기 때문입니다.
  - 그 재질을 쓰는 오브젝트의 분류와 이름이 맞지 않으면 경고하고, 번호가 위 규칙과 다르면 맞는 이름을 제안합니다.
- **Unique의 Part:** 오브젝트 안에서 그 재질이 쓰이는 부분(PascalCase)입니다. 전체라면 `All`입니다.

**Type** (재질의 물리적 분류)

| 코드 | 분류 | 코드 | 분류 |
|---|---|---|---|
| `Stn` | 돌, 대리석, 벽돌 | `Gls` | 유리, 반투명 소재 |
| `Met` | 철, 스테인리스, 알루미늄 등 금속 | `Rub` | 고무, 실리콘 |
| `Pla` | ABS, 아크릴, PE 등 플라스틱 | `Pnt` | 도장, 코팅 |
| `Con` | 콘크리트, 시멘트 | `Emi` | 발광(LED, 디스플레이) |
| `Wod` | 원목, 합판, 목재 | `Cer` | 세라믹, 도기, 타일 |
| `Fab` | 천, 직물, 메쉬 | `Lth` | 가죽, 인조가죽 |
| | | `Ppr` | 종이, 골판지 |

"기타" Type은 두지 않습니다. 분류하기 애매하면 가장 가까운 Type을 쓰고, 자주 생기면 Type을 추가합니다. 오브젝트 분류의 `ETC`와 헷갈리지 않게 하려는 것입니다.

**MaterialName** (표면 상태). 목록 밖의 단어는 경고합니다.

| 분류 | 단어 |
|---|---|
| 표면 가공·마감 | `Painted` `Polished` `Matte` `Glossy` `Brushed` `Plated` `Coated` `VarnishGlossy` `VarnishSemiGloss` `VarnishMatte` |
| 노후화·훼손 | `Rusted` `Scratched` `Worn` `Dirty` `Peeling` |
| 패턴·구조 | `Tiled` `Corrugated` `Checkered` `Mesh` `Pressed` `Weaved` |
| 기본 | `Raw` `Clear` |

**Color** (Shared에서는 필수)

| 표기 | 색상 | 표기 | 색상 | 표기 | 색상 |
|---|---|---|---|---|---|
| `Red` | 빨강 | `Wht` | 흰색 | `Pnk` | 분홍 |
| `Org` | 주황 | `Blk` | 검정 | `Prp` | 보라 |
| `Yel` | 노랑 | `Gry` | 회색 | `Nvy` | 남색 |
| `Grn` | 초록 | `Brn` | 갈색 | `Cyn` | 청록 |
| `Blu` | 파랑 | `Bge` | 베이지 | `Mnt` | 민트 |
| `Trp` | 투명 | `Ivr` | 아이보리 | `Olv` | 올리브 |
| `Slv` | 은색 | `Khk` | 카키 | `Wne` | 와인 |
| `Gld` | 금색 | `Cpr` | 구리색 | `Brz` | 청동색 |

크롬처럼 마감을 뜻하는 것은 색이 아니라 MaterialName으로 씁니다(`M_Met_Plated_Slv_01_Prm`).

**프로젝트에서 추가하는 Type·MaterialName·Color**

위 목록에 없는 것은 프로젝트에서 추가할 수 있습니다. 추가한 항목은 컨벤션 설정에 저장되고 Save Convention JSON에 같이 들어가 팀과 공유됩니다. 검사에서는 기본 목록과 똑같이 인정됩니다.

| JSON 키 | 형식 | 예 |
|---|---|---|
| `custom_types` | `코드:설명`, 쉼표로 구분. 코드는 세 글자 `Xxx`이고 기존 Type·오브젝트 분류 코드와 겹치면 안 됨 | `Brk:Brick, Cor:Cork` |
| `custom_material_names` | PascalCase 단어, 쉼표로 구분 | `Sandblasted, Embossed` |
| `custom_colors` | `코드:이름:#RRGGBB`(색은 생략 가능), 쉼표로 구분 | `Tel:Teal:#008080` |

Qt 시트의 Name Builder에서 각 목록 옆 **＋** 버튼으로 추가하거나, Naming Convention 패널의 Extra Types / Extra Material Names / Extra Colors 칸에 직접 적습니다(지우기·고치기도 이 칸에서).

### 텍스처 이름 (기본: 구조형)

텍스처는 자기 머티리얼 이름에서 `M_`를 `T_`로, Property를 **MapType**으로 바꾼 이름입니다.

```
M_Met_Painted_Yel_01_Tex   →  T_Met_Painted_Yel_01_BC, T_Met_Painted_Yel_01_N
M_FUR_Chair01_Seat_01_Tex  →  T_FUR_Chair01_Seat_01_BC
```

| 표기 | 종류 | 표기 | 종류 |
|---|---|---|---|
| `BC` | Base Color (Albedo) | `E` | Emissive |
| `N` | Normal | `A` | Alpha (Opacity) |
| `M` | Metallic | `SSS` | Subsurface Scattering |
| `R` | Roughness | `CC` | Clear Coat |
| `ORM` | Occlusion·Roughness·Metallic (R·G·B) | `TR` | Transmission |
| `MRA` | Metallic·Roughness·AO (R·G·B) | `H` | Height (Displacement) |
| | | `S` | Specular |

- **MapType 판별:** 셰이더 연결로 용도를 판별해 이름과 대조합니다. 판별할 수 없으면 목록 안의 MapType은 모두 통과입니다.
- **ORM과 MRA:** Separate Color에서 Metallic이 R 채널이면 `MRA`, B 채널이면 `ORM`으로 판별합니다.
- **빠진 맵:** AO·Mask·Glossiness는 Blender Principled BSDF와 USDZ에 바로 쓰는 입력이 없어서 목록에서 뺐습니다.
- **파일 이름:** 이미지 데이터 이름과 디스크의 **파일 이름**(확장자 제외)이 같아야 합니다. 다르면 경고만 하고, 파일 이름은 자동으로 바꾸지 않습니다.
- **Pack 금지:** 텍스처는 `.blend`에 Pack하지 않고 프로젝트의 텍스처 폴더 파일을 참조합니다. Pack된 이미지는 경고합니다. 공유가 꼭 필요할 때만 제한적으로 Pack합니다.
- **폴더:** 파일 경로에 `texture_folders`(기본 `03_Textures, textures`) 중 하나가 없으면 경고합니다.
- USDZ로 내보낼 때 구워지는 텍스처도 이 규칙대로 이름이 붙습니다.

### 운영 원칙

- 머티리얼 이름은 짧고 명확하게 씁니다.
- 외부에서 받은 기본 이름(`Material`, `Material.001`)은 그대로 쓰지 않습니다.
- 멀티 머티리얼 오브젝트의 자동화 규칙은 별도 스크립트 정책으로 정합니다.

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
| `object_categories` | `true` | 분류 코드 구조(1절, 5절). 끄면 IFC 클래스별 접두사(`FUR_`, `LT_` …) 방식 |
| `number_digits` | `2` | 이름 뒤 번호의 자릿수 (분류 코드 구조일 때). 정확히 이 자릿수만 허용 |
| `prefix_mesh` | `SM_` | 일반 메시 (스태틱 메시) |
| `prefix_skinned` | `SK_` | 아마추어로 변형되는 메시 (Armature 모디파이어 또는 아마추어 부모) |
| `prefix_armature` | `SKEL_` | 아마추어 |
| `prefix_light` | `LGT_` | 라이트 |
| `prefix_camera` | `CAM_` | 카메라 |
| `prefix_empty` | (없음) | Empty |
| `prefix_curve` | (없음) | 커브 |
| `prefix_other` | (없음) | 그 밖의 타입 |
| `object_pattern` | (없음) | 추가 정규식 (6절) |
| `floor_pattern` | `SM_STR_*_Floor*` | Hierarchy 단계의 바닥 Plane 이름 (`*`·`?` 와일드카드, 쉼표로 여러 개) |
| `wall_pattern` | `SM_STR_*_Wall*` | 벽 메시 이름 (원점 규칙, 벽 ifc_class) |

### 3.3 머티리얼

| JSON 키 | 기본값 | 설명 |
|---|---|---|
| `material_structure` | `true` | 머티리얼·텍스처 구조형 이름(1절). 끄면 아래 접두사·Case·용도 접미사만 검사 |
| `texture_folders` | `03_Textures, textures` | 텍스처 파일이 있어야 하는 폴더 (구조형일 때) |
| `material_case` | `PASCAL` | 본문 Case (구조형이 꺼져 있을 때) |
| `prefix_material` | `M_` | 접두사 (구조형이 꺼져 있을 때) |
| `material_pattern` | (없음) | 추가 정규식 |

Grease Pencil 머티리얼과 다른 파일에서 링크한 머티리얼은 검사하지 않습니다.

### 3.4 텍스처

텍스처는 셰이더의 Image Texture 노드가 쓰는 **이미지 데이터 이름**을 검사합니다. 디스크의 파일 이름은 바꾸지 않습니다. 구조형(기본)에서는 1절의 MapType을 쓰고, 아래 접두사·접미사 설정은 구조형이 꺼져 있을 때만 씁니다.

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
| `suffix_subsurface` | `_SSS` | Subsurface |
| `suffix_coat` | `_CC` | Clear Coat |
| `suffix_transmission` | `_TR` | Transmission |
| `texture_pattern` | (없음) | 추가 정규식 |

**용도는 셰이더 연결로 자동 판별합니다.**

| 연결 위치 | 판별 결과 |
|---|---|
| Principled BSDF의 Base Color / Normal / Roughness / Metallic / Specular IOR Level / Emission Color / Alpha | 해당 용도 |
| Principled BSDF의 Subsurface Weight·Radius·Scale / Coat Weight·Roughness·Tint / Transmission Weight | Subsurface / Clear Coat / Transmission |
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

## 5. 분류 코드와 IFC 클래스 (디지털 트윈 프로젝트)

### 5.1 분류 코드 (기본, `object_categories = true`)

메시 이름의 분류 코드는 커스텀 프로퍼티 `ifc_class`로 정해집니다. `ifc_class`가 없으면 아래 코드 중 아무것이나 쓸 수 있고, 코드가 없으면 `ETC`를 제안합니다. `ifc_class`가 있는데 다른 코드를 쓰면 오류입니다(예: `IfcFurniture`인데 `SM_APP_…`).

| 코드 | 뜻 | `ifc_class` |
|---|---|---|
| `STR` | 구조·건축 | `IfcWall`, `IfcSlab`, `IfcCovering`, `IfcRailing`, `IfcSpace`(메시일 때) |
| `OPN` | 개구부 | `IfcDoor`, `IfcWindow` |
| `FUR` | 가구 | `IfcFurniture` |
| `APP` | 가전 | `IfcElectricAppliance`, `IfcCommunicationsAppliance` |
| `LIT` | 조명기구 | `IfcLightFixture` |
| `ELE` | 전기 | `IfcElectricDistributionBoard`, `IfcSwitchingDevice`, `IfcOutlet` |
| `HVC` | 냉난방·공조 | `IfcUnitaryEquipment`, `IfcBoiler`, `IfcUnitaryControlElement`, `IfcAirTerminal`, `IfcAirToAirHeatRecovery` |
| `PLB` | 위생·배관 | `IfcSanitaryTerminal`, `IfcValve` |
| `SNS` | 센서 | `IfcSensor` |
| `FIR` | 소방 | `IfcFireSuppressionTerminal` |
| `SGN` | 표지·안내판 | `IfcSign` |
| `ETC` | 기타 | `IfcBuildingElementProxy`, `ifc_class` 없음 |

조명기구 코드를 `LGT`가 아닌 `LIT`로 한 것은 Blender 라이트 오브젝트 접두사 `LGT_`와 헷갈리지 않게 하려는 것입니다.

공간 계층은 분류 코드 대신 계층 접두사를 씁니다: `IfcProject` → `PRJ_`, `IfcSite` → `SITE_`, `IfcBuilding` → `BLDG_`, `IfcBuildingStorey` → `LV_`, `IfcSpace` → `SPC_`. Hierarchy 단계가 만드는 공간 Empty는 바닥 Plane 이름에서 이름 부분을 가져옵니다(`SM_STR_Living01_Floor` → `SPC_Living01`).

> 분류 코드 표는 코드(`asset_linter/naming.py`의 `CATEGORIES`, `IFC_CATEGORIES`)에 고정되어 있고, JSON 프리셋에는 들어가지 않습니다.

### 5.2 IFC 클래스별 접두사 (`object_categories = false`)

이전 방식입니다. 오브젝트에 커스텀 프로퍼티 `ifc_class`가 있으면 **오브젝트 타입보다 클래스 접두사가 우선**합니다. 접두사를 정하는 우선순위는 다음과 같습니다.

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
| 위생기구 / 밸브 / 센서 / 스프링클러 / 표지 | `IfcSanitaryTerminal` / `IfcValve` / `IfcSensor` / `IfcFireSuppressionTerminal` / `IfcSign` | `SAN_` / `VLV_` / `SNS_` / `FS_` / `SGN_` |
| 통신기기 / 가전 / 가구 / 기타 | `IfcCommunicationsAppliance` / `IfcElectricAppliance` / `IfcFurniture` / `IfcBuildingElementProxy` | `COM_` / `APP_` / `FUR_` / `SM_` |

> 현재 이 표는 코드(`asset_linter/naming.py`의 `IFC_PREFIXES`)에 고정되어 있고, JSON 프리셋에는 들어가지 않습니다. 클래스를 추가하거나 접두사를 바꾸려면 이 표를 수정해야 합니다.

이 방식의 본문은 보통 `<실>_<설명>[_<번호>]` 형식입니다. 예: `LT_Living_Main`, `SNS_Kitchen_Gas`, `WAL_Ext_01`. 이 방식을 쓸 때는 `floor_pattern`·`wall_pattern`도 `SLB_*`·`WAL_*`로 바꿔 주세요.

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

예: `wood_floor_nor_gl_4k.png` → `T_WoodFloor_N`, `ORM_metal` → `T_Metal_ORM`

오브젝트(분류 코드 방식)는 이렇게 만듭니다.

- 알려진 접두사(분류 코드 포함)를 떼고 남은 단어를 PascalCase로 붙인 뒤 번호를 붙입니다. 이름 끝에 번호가 있으면 그 번호를, 없으면 `01`을 쓰고, 이미 있으면 다음 번호로 올립니다.
- 이미 `<타입>_<분류>_` 구조인 이름은 부위를 유지합니다(`SM_STR_room01_wall` → `SM_STR_Room01_Wall`).
- `ifc_class`가 없으면 이전 방식의 클래스 접두사에서 분류를 추정합니다(`LT_Ceiling` → `SM_LIT_Ceiling01`, `SW_Light` → `SM_ELE_Light01`).
- 그것도 없으면 이름 속 단어로 추정합니다. 여러 단어가 걸리면 뒤쪽 단어가 우선입니다. 못 찾으면 `ETC`입니다.
  - `STR`: Wall, Floor, Ceiling, Slab, Roof, Column, Pillar, Beam, Stair, Railing, Partition
  - `OPN`: Door, Window
  - `FUR`: Chair, Table, Sofa, Couch, Bed, Desk, Shelf, Cabinet, Stool, Bench, Wardrobe, Drawer, Dresser
  - `APP`: Fridge, Refrigerator, TV, Washer, Cooktop, Oven, Microwave, Purifier, WallPad
  - `LIT`: Lamp, Light, Bulb, Chandelier, Pendant, Sconce, Downlight
  - `ELE`: Switch, Outlet, Socket, Plug
  - `HVC`: Aircon, Conditioner, Boiler, Heater, Radiator, Vent, Diffuser, Fan, Thermostat
  - `PLB`: Toilet, Sink, Basin, Faucet, Shower, Bathtub, Tub, Valve
  - `SNS`: Sensor, Detector
  - `FIR`: Sprinkler, Extinguisher
  - `SGN`: Sign, Signage, Signboard, Nameplate
  - 예: `Ceiling` → `SM_STR_Ceiling01`, `Door.001` → `SM_OPN_Door01`, `WallLamp` → `SM_LIT_WallLamp01`
  - 추정은 제안 이름에만 쓰입니다. 검사는 `ifc_class`와 이름의 분류 코드로 합니다.
- 인스턴스는 한 이름을 같이 씁니다. 규칙에 맞는 인스턴스가 있으면 그 이름에 다음 `.NNN`을 붙이고(`chair copy` → `SM_FUR_Chair01.002`), 하나도 없으면 오류가 가장 적은 인스턴스(같으면 이름순)의 제안 이름을 기준으로 합니다. 예: `SM_Bench`, `SM_Bench_02`, `bench copy` → `SM_ETC_Bench01`, `SM_ETC_Bench01.001`, `SM_ETC_Bench01.002`

예: `SM_Table_02` → `SM_ETC_Table02`, `LT_Living_Main`(IfcLightFixture) → `SM_LIT_LivingMain01`, `SM_FUR_Sofa` → `SM_FUR_Sofa01`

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
  "object_categories": true,
  "number_digits": 2,
  "prefix_mesh": "SM_",
  "prefix_skinned": "SK_",
  "prefix_armature": "SKEL_",
  "prefix_light": "LGT_",
  "prefix_camera": "CAM_",
  "prefix_empty": "",
  "prefix_curve": "",
  "prefix_other": "",
  "object_pattern": "",
  "material_structure": true,
  "texture_folders": "03_Textures, textures",
  "custom_types": "",
  "custom_material_names": "",
  "custom_colors": "",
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
  "suffix_subsurface": "_SSS",
  "suffix_coat": "_CC",
  "suffix_transmission": "_TR",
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
