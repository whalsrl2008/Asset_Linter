"""UI language (Preferences > Add-ons > Asset Linter > Language): English or Korean.

Only what people read is translated: labels, buttons, tooltips, issue messages and notes. Everything that is
part of a name stays English: prefixes, codes (Met, FUR, BC), names (SM_FUR_Chair01) and forms (<Color>).

The code writes English; text is translated where it is shown, so the checks and the tests never depend on
the language. Fixed text goes through a table, messages with names or numbers in them through patterns.
"""

import re

import bpy

LANGUAGE_ITEMS = [
    ('EN', "English", "Show the interface in English"),
    ('KO', "한국어", "인터페이스를 한국어로 표시 (이름 규칙은 항상 영어)"),
]


def language():
    try:
        return bpy.context.preferences.addons[__package__].preferences.language
    except (AttributeError, KeyError):
        return 'EN'


def korean():
    return language() == 'KO'


# MARK: fixed text

KO = {
    # Steps and kinds
    "Scale": "스케일", "Geometry": "지오메트리", "Normals": "노멀", "Origin": "원점", "Hierarchy": "계층", "Front": "정면", "Objects": "오브젝트",
    "Materials": "머티리얼", "Export": "내보내기", "Object": "오브젝트", "Material": "머티리얼", "Texture": "텍스처",
    "Placement": "배치", "Placement (hierarchy)": "배치 (계층)", "Shader (export check)": "셰이더 (내보내기 검사)",
    "Step 1: every object at scale 1, 1, 1, and every face facing the way it is seen from":
        "1단계: 모든 오브젝트를 스케일 1, 1, 1로, 모든 면이 보이는 쪽을 향하게",
    "Step 2: each model's origin, by its mount or picked in the preview":
        "2단계: 모델마다 원점. 설치 위치(mount) 규칙대로, 또는 미리보기에서 직접 지정",
    "Step 3: group the objects standing on each floor plane": "3단계: 바닥 위 오브젝트를 공간으로 묶기",
    "Step 4: pick each model's front face in the preview": "4단계: 미리보기에서 모델마다 정면 지정",
    "Step 5: object names": "5단계: 오브젝트 이름",
    "Step 6: material and texture names": "6단계: 머티리얼·텍스처 이름",
    "Step 7: shaders must be flat (image textures only) before USDZ export":
        "7단계: USDZ로 내보내기 전에 셰이더가 단순해야 함 (이미지 텍스처만)",
    # Status
    "OK": "통과", "Warning": "경고", "Error": "오류",
    # Columns
    "Type": "종류", "Name": "이름", "Status": "상태", "Issue": "문제", "Suggestion": "제안", "Info": "정보",
    # Top bar and list
    "Scan": "스캔", "Focus on select": "선택 시 이동", "Selected": "선택한 것", "Scene": "장면", "File": "파일",
    "Issues only": "문제만", "Detailed": "자세히", "Simple": "간단히", "Filter by name": "이름으로 찾기",
    "Apply to Selected": "선택 항목 적용", "Apply All Visible": "보이는 항목 모두 적용",
    "Group Selected": "선택 항목 묶기", "Group All Visible": "보이는 항목 모두 묶기", "Export USDZ…": "USDZ 내보내기…",
    "Fix the errors in this step before moving on": "다음 단계로 가기 전에 이 단계의 오류를 고치세요",
    "Ready to export": "내보낼 준비 완료", "No items yet. Press Scan.": "아직 항목이 없습니다. 스캔을 누르세요.",
    "Select an item in the list": "목록에서 항목을 고르세요",
    "This data-block was removed. Scan again.": "이 데이터가 삭제되었습니다. 다시 스캔하세요.",
    "Fixed in this session (had issues, has none now)": "이번 작업에서 고친 항목 (문제가 있었다가 지금은 없음)",
    # Preview
    "Material Preview": "머티리얼 미리보기", "Solid": "솔리드", "Overlays": "오버레이", "Isolate": "격리",
    "Frame": "맞춤", "Ghost opacity": "고스트 불투명도", "Hide Done": "완료 숨기기",
    "Hide the models that passed every step, with their materials and textures. The selected item stays visible":
        "모든 단계를 통과한 모델을 숨깁니다(머티리얼·텍스처 포함). 선택한 항목은 계속 보입니다",
    "Hide the models that passed every step, with their materials and textures. "
    "The selected item stays visible. Undone before saving and when turned off":
        "모든 단계를 통과한 모델을 숨깁니다(머티리얼·텍스처 포함). 선택한 항목은 계속 보이며, 저장할 때와 끌 때 원래대로 돌아옵니다",
    "Grid, selection outline and other 3D View overlays": "그리드, 선택 외곽선 등 3D 뷰 오버레이",
    "Show the selected item as usual and everything else as a translucent ghost":
        "선택한 항목은 그대로, 나머지는 반투명 고스트로 표시",
    "Point the preview at the selected item again (or double-click the preview)":
        "미리보기를 선택한 항목에 다시 맞춤 (미리보기 더블클릭도 같음)",
    "Drag: orbit · Shift+drag or middle drag: pan · Wheel: zoom · Double-click: frame":
        "드래그: 회전 · Shift+드래그 또는 가운데 드래그: 이동 · 휠: 확대 · 더블클릭: 맞춤",
    "Front": "정면", "Suggested": "추천", "Click a point to set the origin by hand": "점을 클릭하면 원점을 직접 지정",
    "Origin (by hand)": "원점 (직접 지정)",
    # Details
    "Expected": "규칙", "Issues": "문제", "Apply": "적용", "Fix": "고치기", "Set": "설정", "Group": "묶기",
    "Group under": "묶을 곳", "Follows the convention": "규칙에 맞음", "Info": "정보", "Custom Properties": "커스텀 프로퍼티",
    "Key": "키", "Value": "값", "key": "키", "value": "값", "Add": "추가", "Remove": "삭제",
    "Remove the selected property": "선택한 프로퍼티 삭제",
    "Only text, numbers and true/false can be edited here": "여기서는 텍스트, 숫자, true/false만 고칠 수 있음",
    "Parent": "부모", "Collections": "컬렉션", "Location (m)": "위치 (m)", "Rotation (°)": "회전 (°)",
    "Dimensions (m)": "크기 (m)", "Mesh": "메시", "Display": "표시", "Bones": "본", "Deforms": "변형 대상",
    "Light": "라이트", "Camera": "카메라", "Children": "자식", "Visible": "보임", "Yes": "예", "No (hidden)": "아니오 (숨김)",
    "Instances": "인스턴스", "Used by": "사용하는 오브젝트", "Textures": "텍스처", "Nodes": "노드",
    "Render Method": "렌더 방식", "Users": "사용 수", "Size": "해상도", "Color Space": "색 공간", "Source": "소스",
    "Packed": "Pack", "Used in": "사용하는 머티리얼", "Usage": "용도", "No node tree": "노드 트리 없음",
    "Not loaded": "불러오지 않음", "Floor plane": "바닥", "None below the origin": "원점 아래에 없음",
    "Mount": "설치 위치", "Auto": "자동", "Floor": "바닥", "Wall": "벽", "Ceiling": "천장",
    "Where the object is installed; decides where its origin belongs.\nStored in the custom property 'mount'.":
        "오브젝트가 설치되는 곳. 원점 위치를 정합니다.\n커스텀 프로퍼티 'mount'에 저장됩니다.",
    "Back to Auto": "자동으로 되돌리기",
    "Keep As Is": "현재대로 유지", "Keep Selected As Is": "선택 항목 현재대로 유지", "Kept as is": "현재대로 유지함",
    "Already right: keep the origin where it is and stop checking it (nothing moves; Back to Auto undoes it)":
        "이미 맞음: 원점을 지금 위치 그대로 두고 더 검사하지 않음 (아무것도 안 움직임, '자동으로 되돌리기'로 취소)",
    "Accept the selected origins where they are now; nothing moves (Back to Auto undoes it)":
        "선택한 원점을 지금 위치 그대로 인정. 아무것도 안 움직임 ('자동으로 되돌리기'로 취소)",
    "The selected objects belong where they are now (a switch or a sign on a room's edge): "
    "keep them in their space; moving one to another space checks it again":
        "선택한 오브젝트가 지금 공간에 있는 게 맞음 (방 경계의 스위치·표지판 등): 그대로 둠. "
        "다른 공간으로 옮기면 다시 검사함",
    "Kept outside the spaces": "공간 밖에 그대로 둠",
    "Already right: accept this row as it is, without changing the model (an origin counts as set by hand, "
    "normals pass until the mesh changes, a front no longer matters)":
        "이미 맞음: 모델을 바꾸지 않고 지금 그대로 인정 (원점은 직접 지정, 노멀은 메시가 바뀔 때까지 통과, 정면은 상관없음으로 처리)",
    "Kept": "유지", "Check Again": "다시 검사",
    "Forget Keep As Is and check the faces again": "'현재대로 유지'를 풀고 면을 다시 검사",
    "Kept as is: the normals pass until the mesh changes": "현재대로 유지: 메시가 바뀔 때까지 노멀 통과",
    "Already right: accept the normals as they are and stop flagging them "
    "(nothing turns; checked again when the mesh changes, or with Check Again)":
        "이미 맞음: 노멀을 지금 그대로 인정하고 더 표시하지 않음 (아무것도 안 뒤집음, 메시가 바뀌거나 '다시 검사'를 누르면 다시 검사)",
    "Accept the selected meshes' normals as they are; nothing turns (Check Again undoes it)":
        "선택한 메시의 노멀을 지금 그대로 인정. 아무것도 안 뒤집음 ('다시 검사'로 취소)",
    "Front doesn't matter": "정면 상관없음",
    "Front doesn't matter: kept as is": "정면 상관없음: 현재대로 유지",
    "Front doesn't matter: pick a side above to set one": "정면 상관없음: 위에서 면을 고르면 정면이 정해짐",
    "The front doesn't matter for this model (round, symmetric): leave it as it is and stop flagging it "
    "(nothing turns; picking a side sets it)":
        "정면이 상관없는 모델(둥근 모양, 대칭): 그대로 두고 더 표시하지 않음 (아무것도 안 돌림, 면을 고르면 정면이 정해짐)",
    "The selected models' front doesn't matter: leave them as they are (picking a side sets it)":
        "선택한 모델은 정면 상관없음: 그대로 둠 (면을 고르면 정면이 정해짐)",
    "Let the mount rule check this origin again; it stays where it is until you fix it":
        "설치 위치 규칙으로 다시 검사. 고치기 전까지 원점은 그대로",
    "Click a point on the box in the preview to set the origin by hand": "미리보기 상자의 점을 클릭하면 원점을 직접 지정",
    "No geometry of its own: origin not checked": "자기 지오메트리가 없음: 원점 검사 안 함",
    "Move the origin without moving the mesh (instances follow)": "메시는 그대로 두고 원점만 이동 (인스턴스도 함께)",
    "Front axis": "정면 축", "Front side": "정면 쪽",
    "Turn the mesh so that side faces the front axis; nothing moves on screen":
        "그 면이 정면 축을 보도록 메시를 회전. 화면상 변화 없음",
    "Or": "또는", "Make Single User & Apply": "분리 후 적용", "Reset to 1, 1, 1": "1, 1, 1로 되돌리기",
    "Give each scale its own copy of the data (instances at the same scale keep sharing one), then apply the scale; "
    "nothing moves on screen":
        "스케일마다 데이터 복사본을 따로 주고(같은 스케일끼리는 공유) 스케일을 적용. 화면상 변화 없음",
    "Set the scale to 1, 1, 1 without applying it: the object shrinks or grows on screen":
        "적용하지 않고 스케일 값만 1, 1, 1로. 화면에서 크기가 바뀜",
    "Scale the data and set the object back to 1, 1, 1; nothing moves on screen (instances follow)":
        "데이터에 스케일을 굽고 오브젝트는 1, 1, 1로. 화면상 변화 없음 (인스턴스도 함께)",
    "Rename to the suggested name": "제안한 이름으로 바꾸기", "Set ifc_class = IfcWall": "ifc_class = IfcWall 설정",
    "Put the floor plane and this object under the space empty (created when missing)":
        "바닥과 이 오브젝트를 공간 Empty 아래로 (없으면 만듦)",
    "What the texture is used for; decides the required suffix": "텍스처의 용도. 필요한 접미사를 정함",
    "Export (USDZ)": "내보내기 (USDZ)", "Flat: exports as shown": "단순함: 보이는 그대로 내보냄",
    "Baked into a texture on export": "내보낼 때 텍스처로 구움", "Exported inaccurately": "부정확하게 내보내짐",
    "Show Node": "노드 보기", "Where its mount puts it": "설치 위치 규칙대로", "Set by hand": "직접 지정",
    "Scale 1, 1, 1": "스케일 1, 1, 1", "Grouped": "묶임", "Not on a floor plane": "바닥 위에 없음",
    "Wall, not grouped into a space": "벽 (공간에 묶지 않음)",
    # Name builder
    "Alike Materials": "비슷한 머티리얼", "Use Instead": "대신 사용",
    "Use an Existing Material": "기존 머티리얼 사용", "Use an Existing Material...": "기존 머티리얼 사용...",
    "Only materials whose names follow the convention are listed": "이름이 컨벤션에 맞는 머티리얼만 보입니다",
    "No material follows the convention": "컨벤션에 맞는 머티리얼 없음",
    "Copy File as Named": "이름대로 파일 복사", "File name": "파일명",
    "The texture file could not be copied": "텍스처 파일을 복사할 수 없습니다",
    "Copy the file next to it under the image's name and use the copy; the original stays for other .blend "
    "files (delete it yourself when nothing uses it)":
        "이미지 이름으로 같은 폴더에 파일을 복사해 그 복사본을 씁니다. 원본은 다른 .blend 파일을 위해 남겨 둡니다 "
        "(아무도 안 쓰면 직접 지우세요)",
    "Copy the texture's file next to it under the image's name and use the copy; the original stays for other "
    ".blend files (delete it yourself when nothing uses it)":
        "이미지 이름으로 같은 폴더에 텍스처 파일을 복사해 그 복사본을 씁니다. 원본은 다른 .blend 파일을 위해 "
        "남겨 둡니다 (아무도 안 쓰면 직접 지우세요)",
    "Pick one of the file's materials whose name follows the convention and put it on every object using the "
    "selected one (the selected one is removed once nothing uses it)":
        "이름이 컨벤션에 맞는 머티리얼 중 하나를 골라, 선택한 머티리얼을 쓰는 모든 오브젝트에 씌웁니다 "
        "(아무도 안 쓰게 되면 선택한 머티리얼은 삭제)",
    "Same shader setup and textures, values within a glance: no need for one more material":
        "셰이더 구성과 텍스처가 같고 값 차이도 눈에 띄지 않음: 머티리얼을 하나 더 만들 필요 없음",
    "Put this alike material on every object using the selected one, instead of keeping a near copy "
    "(the copy is removed once nothing uses it)":
        "선택한 머티리얼을 쓰는 모든 오브젝트에 이 비슷한 머티리얼을 대신 씌움 (아무도 안 쓰게 된 사본은 삭제)",
    "Name Builder": "이름 만들기", "Kind": "구분", "Shared": "공용 (Shared)", "Unique": "전용 (Unique)",
    "Material Name": "표면 상태", "Color": "색", "Category": "분류", "Asset Name": "에셋 이름", "Part": "부위",
    "Variant": "번호", "Property": "속성", "Rename the material to the name above": "위 이름으로 머티리얼 이름 바꾸기",
    "Shared: no texture of its own, or used by several assets.\nUnique: textures made for one asset.":
        "공용: 자기 텍스처가 없거나 여러 에셋이 같이 씀.\n전용: 한 에셋을 위해 만든 텍스처가 있음.",
    "No texture of its own, or used by several assets": "자기 텍스처가 없거나 여러 에셋이 같이 씀",
    "Textures made for one asset": "한 에셋을 위해 만든 텍스처가 있음",
    "The object's name without prefix, category and number (SM_FUR_Chair01 -> Chair)":
        "오브젝트 이름에서 접두사·분류·번호를 뺀 것 (SM_FUR_Chair01 → Chair)",
    "Where on the asset the material goes, in PascalCase; All for the whole asset":
        "에셋에서 이 재질이 쓰이는 부분 (PascalCase). 전체면 All",
    "Add a material Type": "재질 종류 추가", "Add a material name": "표면 상태 추가", "Add a color": "색 추가",
    "Code": "코드", "Description": "설명", "Word": "단어",
    # Help tooltips
    "Types": "재질 종류 (Type)", "Object categories": "오브젝트 분류", "Material names": "표면 상태 (MaterialName)",
    "Colors": "색", "Map types": "맵 종류 (MapType)",
    "Finish & treatment": "가공·마감", "Aging & damage": "노후화·훼손", "Pattern & structure": "패턴·구조",
    "Raw": "기본", "Project": "프로젝트 추가",
    # Type, category, map labels in lists
    "Stone, marble, brick": "돌, 대리석, 벽돌", "Metal": "금속", "Plastic": "플라스틱", "Concrete, cement": "콘크리트, 시멘트",
    "Wood": "목재", "Fabric": "직물", "Glass": "유리", "Rubber, silicone": "고무, 실리콘", "Paint, coating": "도장, 코팅",
    "Emissive": "발광", "Ceramic, porcelain, tile": "세라믹, 도기, 타일", "Leather": "가죽", "Paper, cardboard": "종이, 골판지",
    "Structure": "구조·건축", "Opening": "개구부", "Furniture": "가구", "Appliance": "가전", "Lighting": "조명기구",
    "Electrical": "전기", "HVAC": "냉난방·공조", "Plumbing": "위생·배관", "Sensor": "센서", "Fire": "소방", "Sign": "표지", "Other": "기타",
    "Red": "빨강", "Orange": "주황", "Yellow": "노랑", "Green": "초록", "Blue": "파랑", "Transparent": "투명",
    "Silver": "은색", "Gold": "금색", "White": "흰색", "Black": "검정", "Gray": "회색", "Brown": "갈색", "Beige": "베이지",
    "Ivory": "아이보리", "Khaki": "카키", "Copper": "구리색", "Pink": "분홍", "Purple": "보라", "Navy": "남색",
    "Cyan": "청록", "Mint": "민트", "Olive": "올리브", "Wine": "와인", "Bronze": "청동색",
    "Base Color (Albedo)": "기본 색 (Albedo)", "Normal": "노멀", "Metallic": "금속성", "Roughness": "거칠기",
    "Alpha (Opacity)": "알파 (불투명도)", "Subsurface Scattering": "표면하 산란", "Clear Coat": "클리어 코트",
    "Transmission": "투과", "Height (Displacement)": "높이 (변위)", "Specular": "반사", "Base Color": "기본 색",
    "Emission": "발광", "Alpha": "알파", "Height": "높이", "Subsurface": "표면하 산란", "Unknown": "알 수 없음",
    # Issues without names in them
    "Empty name": "이름이 비어 있음", "Duplicate numbering ('.001')": "Blender 자동 번호('.001')가 붙음",
    "File extension in name": "이름에 파일 확장자가 있음", "Non-ASCII characters": "영문이 아닌 문자가 있음",
    "Contains spaces": "공백이 있음", "Nothing between prefix and suffix": "접두사와 접미사 사이가 비어 있음",
    "Does not match custom pattern": "추가 정규식에 맞지 않음",
    "Custom pattern is not a valid regex": "추가 정규식이 올바르지 않음",
    "MI_ (Material Instance) is for engines: use M_ in Blender": "MI_(Material Instance)는 엔진용: Blender에서는 M_",
    "AssetName should be PascalCase": "AssetName은 PascalCase여야 함",
    "Part should be PascalCase (All for the whole object)": "부위는 PascalCase (전체면 All)",
    "Should end in _Prm (no image texture) or _Tex": "_Prm(이미지 텍스처 없음) 또는 _Tex로 끝나야 함",
    "Missing map type at the end": "끝에 맵 종류(MapType)가 없음",
    "Packed into the .blend: keep textures as files in the texture folder":
        ".blend에 Pack됨: 텍스처는 텍스처 폴더의 파일로 두세요",
    "Wall without an ifc_class: set IfcWall": "ifc_class가 없는 벽: IfcWall로 설정",
    "No ifc_class yet: grouping makes it an IfcSlab": "아직 ifc_class 없음: 묶으면 IfcSlab이 됨",
    "Origin not fixed yet: fix it in the Origin step first": "원점이 아직 안 고쳐짐: 원점 단계에서 먼저 고치세요",
    "Origin lies outside the object's footprint: fix it in the Origin step first":
        "원점이 오브젝트 바닥 면적 밖에 있음: 원점 단계에서 먼저 고치세요",
    "Instances at different scales: see the buttons below": "인스턴스끼리 스케일이 다름: 아래 버튼을 쓰세요",
    "Armature: apply its scale by hand (Ctrl+A)": "아마추어: 스케일을 직접 적용하세요 (Ctrl+A)",
    "Front not set: click its front face in the preview": "정면 미지정: 미리보기에서 정면을 클릭하세요",
    "Data-block was removed, scan again": "데이터가 삭제됨, 다시 스캔하세요",
    "No Principled BSDF: exported as an approximation": "Principled BSDF 없음: 근사치로 내보내짐",
    "Displacement is not exported": "Displacement는 내보내지지 않음",
    "Should be <Name><number>[_<Part>], e.g. Unit1203": "<Name><번호>[_<Part>] 형식이어야 함 (예: Unit1203)",
    "Should be <Name>[<number>][_<Part>], e.g. Entrance": "<Name>[<번호>][_<Part>] 형식이어야 함 (예: Entrance)",
    "Should be <Name><number> or <number>, e.g. Dong101": "<Name><번호> 또는 <번호> 형식이어야 함 (예: Dong101)",
    "Should be <Name><number> or floor code, e.g. B1F": "<Name><번호> 또는 층 표기여야 함 (예: B1F)",
    "Set the ifc_class its prefix stands for; the name stays": "접두사에 맞는 ifc_class를 넣습니다. 이름은 그대로입니다",
    # Suggestions and notes
    "Apply scale": "스케일 적용", "Scale applied": "스케일 적용됨", "Origin moved": "원점 이동됨", "Faces flipped": "면 뒤집음",
    "Front turned": "정면 회전됨", "Usage changed": "용도 변경됨",
    "Choose where to save in the Blender window": "Blender 창에서 저장 위치를 고르세요",
    "Split by scale and applied": "스케일별로 분리 후 적용됨", "Scale reset to 1, 1, 1": "스케일을 1, 1, 1로 되돌림",
    "box center": "상자 중심",
    "All faces point inward": "모든 면이 안쪽을 향함",
    "All faces point outward: an interior is seen from inside": "모든 면이 바깥을 향함: 실내 공간은 안에서 보므로 안쪽이어야 함",
    "Every face facing the right way": "모든 면이 올바른 쪽을 향함",
    "Flip the faces facing the wrong way (instances share the mesh)": "잘못된 쪽을 향한 면 뒤집기 (인스턴스도 함께)",
    "Outward": "바깥쪽", "Inward": "안쪽", "Shape": "형태", "Closed mesh": "닫힌 메시",
    "Open mesh: only faces against their neighbours count": "열린 메시: 이웃 면과 반대인 면만 검사",
    "Expected: faces point the way the mesh is seen from": "규칙: 면이 보이는 쪽을 향함",
    "Outward for objects seen from outside, inward for an interior seen from inside (a room).\n"
    "Auto: inward for an IfcSpace or a closed mesh with other objects inside it.\n"
    "Stored in the custom property 'normals'.":
        "밖에서 보는 물체는 바깥쪽, 안에서 보는 실내 공간(방)은 안쪽.\n"
        "자동: IfcSpace이거나 다른 오브젝트를 안에 품은 닫힌 메시면 안쪽.\n"
        "커스텀 프로퍼티 'normals'에 저장됩니다.",
    "Faces should point the way the mesh is seen from: outward for objects, inward for an interior seen from inside "
    "(a room). The direction is guessed (a closed mesh with other objects inside it, or an IfcSpace, is an interior) "
    "or set in Normals in the details.":
        "면은 보이는 쪽을 향해야 합니다: 물체는 바깥쪽, 안에서 보는 실내 공간(방)은 안쪽. 방향은 추정하거나"
        "(다른 오브젝트를 품은 닫힌 메시나 IfcSpace는 실내) 상세 패널의 노멀에서 정합니다.",
    "Fix flips the wrong faces; instances share the mesh and are fixed together.":
        "Fix는 잘못된 면을 뒤집습니다. 인스턴스는 메시를 공유해서 함께 고쳐집니다.",
    "Names and their rules (prefixes, codes) are always English.": "이름과 이름 규칙(접두사, 코드)은 항상 영어입니다.",
    "Nothing left to check": "더 검사할 것이 없음", "Convention loaded": "컨벤션을 불러옴",
    "Nothing to export: no object matches the limits": "내보낼 것 없음: 조건에 맞는 오브젝트가 없음",
    "Could not open a window": "창을 열 수 없음",
    "Language": "언어",
    # Blender panel: buttons and settings
    "Apply Suggestion": "제안 적용", "Export Objects (CSV)": "오브젝트 CSV 내보내기",
    "Export Sheet (CSV)": "시트 CSV 내보내기", "Export USDZ": "USDZ 내보내기", "Load Convention": "컨벤션 불러오기",
    "Save Convention": "컨벤션 저장", "Open Qt Sheet": "Qt 시트 열기", "Open Sheet Window": "시트 창 열기",
    "Set Front": "정면 지정", "Show": "보기", "Step": "단계", "Next Issue": "다음 문제", "Objects CSV": "오브젝트 CSV",
    "Sheet CSV": "시트 CSV", "All clear": "모두 통과", "Checking...": "확인 중...", "Open Asset Linter": "Asset Linter 열기", "Conventions": "이름 규칙",
    "The Qt sheet is not available in this install": "이 설치본에서는 Qt 창을 사용할 수 없습니다",
    "Choose a file in the Blender window": "Blender 창에서 파일을 고르세요", "Normals not checked": "노멀 검사 안 함", "Press Scan to build the sheet": "스캔을 눌러 시트를 만드세요",
    "Apply All Visible Suggestions": "보이는 제안 모두 적용", "Front side (local):": "정면 쪽 (로컬):",
    "Or click its front face in the sheet window's preview": "또는 시트 창 미리보기에서 정면을 클릭",
    "Or click a point on its box in the sheet window's preview": "또는 시트 창 미리보기에서 상자의 점을 클릭",
    "Expected: image textures straight into the Principled BSDF": "규칙: 이미지 텍스처가 Principled BSDF에 바로 연결",
    "Expected: grouped under its floor plane's space": "규칙: 바닥의 공간 아래에 묶임",
    "Expected: scale 1, 1, 1": "규칙: 스케일 1, 1, 1",
    "Expected: by its mount (custom property 'mount')": "규칙: 설치 위치대로 (커스텀 프로퍼티 'mount')",
    "Wall: ifc_class set": "벽: ifc_class 설정됨", "(removed - scan again)": "(삭제됨 - 다시 스캔)",
    "Armature": "아마추어", "ASCII Only": "영문만", "Case": "대소문자", "Category Codes": "분류 코드",
    "Curve": "커브", "Extra Colors": "추가 색", "Extra Material Names": "추가 표면 상태",
    "Extra Types": "추가 재질 종류", "Flag '.001'": "'.001' 표시", "Floor Planes": "바닥 이름 패턴",
    "Focus on Select": "선택 시 이동", "Front Axis": "정면 축", "Ghost": "고스트", "Issues Only": "문제만",
    "Max Length": "최대 길이", "Number Digits": "번호 자릿수", "Open Shader Editor": "셰이더 에디터 열기",
    "Prefix": "접두사", "Regex": "정규식", "Require Usage Suffix": "용도 접미사 필요", "Scope": "범위",
    "Skinned Mesh": "스킨 메시", "Static Mesh": "스태틱 메시", "Structured Names": "구조형 이름",
    "Texture Folders": "텍스처 폴더", "Walls": "벽 이름 패턴",
}

# MARK: messages with names or numbers in them: (pattern, Korean with \\1 ...)

_PATTERNS = [(re.compile(p), r) for p, r in (
    (r"^Missing prefix '(.+)'$", r"접두사 '\1'가 없음"),
    (r"^Missing suffix '(.+)'(.*)$", r"접미사 '\1'가 없음\2"),
    (r"^Invalid characters: (.+)$", r"허용되지 않는 문자: \1"),
    (r"^Should be (PascalCase|camelCase|snake_case|UPPER_SNAKE)$", r"\1여야 함"),
    (r"^Longer than (\d+) characters$", r"\1자보다 김"),
    (r"^Missing category code after '(.+)'$", r"'\1' 뒤에 분류 코드가 없음"),
    (r"^Category (\w+) does not match ifc_class (\w+) \((\w+)\)$", r"분류 \1이(가) ifc_class \2와 맞지 않음 (\3이어야 함)"),
    (r"^Should be <Name><(\d+)-digit number>\[_<Part>\], e\.g\. (\w+)$", r"<Name><\1자리 번호>[_<Part>] 형식이어야 함 (예: \2)"),
    (r"^No ifc_class yet: Apply sets (\w+)$", r"아직 ifc_class 없음: Apply하면 \1 설정"),
    (r"^(.+): ifc_class = (\w+)$", r"\1: ifc_class = \2 설정"),
    (r"^Should be <Name><(\d+)-digit number>, e\.g\. (\w+)$", r"<Name><\1자리 번호> 형식이어야 함 (예: \2)"),
    (r"^(\w+) light named (\w+)$", r"\1 라이트인데 이름은 \2"),
    (r"^Should be named after its fixture: (.+)$", r"조명기구 이름을 따라야 함: \1"),
    (r"^Should be named after its fixture, numbered: (.+)$", r"조명기구 이름 + 번호여야 함: \1"),
    (r"^Parent (.+) is not a light fixture \((.+)\)$", r"부모 \1은(는) 조명기구가 아님 (\2)"),
    (r"^(\w+) light outside a light fixture: parent it to its (.+) mesh$", r"조명기구 밖의 \1 라이트: \2 메시의 자식으로 두세요"),
    (r"^Unknown Type '(.+)' \((\w+) is an object category, for unique materials\)$",
     r"알 수 없는 Type '\1' (\2는 전용 머티리얼에 쓰는 오브젝트 분류)"),
    (r"^'(.+)' should be (\w+)$", r"'\1'은(는) \2여야 함"),
    (r"^Unknown Type or category '(.+)'$", r"알 수 없는 Type 또는 분류 '\1'"),
    (r"^Unknown material name '(.+)'$", r"알 수 없는 표면 상태 '\1'"),
    (r"^Unknown color '(.+)'$", r"알 수 없는 색 '\1'"),
    (r"^Variant number should have (\d+) digits \(e\.g\. (\d+)\)$", r"번호는 \1자리여야 함 (예: \2)"),
    (r"^Uses image textures: should end in _(\w+)$", r"이미지 텍스처를 씀: _\1로 끝나야 함"),
    (r"^Uses no image texture: should end in _(\w+)$", r"이미지 텍스처를 안 씀: _\1로 끝나야 함"),
    (r"^Missing (.+): (\S+)$", lambda m: f"{_slots(m.group(1))} 없음: {m.group(2)}"),
    (r"^Extra parts? (.+)$", r"남는 부분: \1"),
    (r"^Used by (.+) objects, not (\w+)$", r"\1 오브젝트가 사용함 (\2 아님)"),
    (r"^No object named (\w+) uses it \(used by (.+)\)$", r"\1이라는 오브젝트가 쓰지 않음 (사용: \2)"),
    (r"^AssetName takes the object's number: (\w+)$", r"AssetName에 오브젝트 번호를 넣어야 함: \1"),
    (r"^Used by (\d+) objects: AssetName without the number: (\w+)$",
     r"오브젝트 \1개가 사용함: AssetName에서 번호를 빼야 함: \2"),
    (r"^Used as (.+): should end in _(\w+)$",
     lambda m: f"{'여러 채널 묶음' if m.group(1) == 'Packed' else tr(m.group(1))}(으)로 쓰임: _{m.group(2)}로 끝나야 함"),
    (r"^Should follow its material: (.+)$", r"머티리얼 이름을 따라야 함: \1"),
    (r"^Should be (\S+_<.+)$", r"\1 형식이어야 함"),
    (r"^File name '(.+)' differs from the image name$", r"파일 이름 '\1'이(가) 이미지 이름과 다름"),
    (r"^Not in a texture folder \((.+)\)$", r"텍스처 폴더 밖에 있음 (\1)"),
    (r"^Floor plane not grouped yet \((\d+) objects on it\)$", r"바닥이 아직 묶이지 않음 (위에 오브젝트 \1개)"),
    (r"^Stands on (.+), not grouped under (.+)$", r"\1 위에 있지만 \2에 묶이지 않음"),
    (r"^Kept in (.+)$", r"\1에 그대로 둠"),
    (r"^Scale is (.+?)( \(mirrored\))?, not 1, 1, 1$",
     lambda m: f"스케일이 {m.group(1)}{' (미러)' if m.group(2) else ''}, 1, 1, 1이 아님"),
    (r"^Front was set facing (\S+), the convention is (\S+)$", r"정면이 \1로 지정됨, 규칙은 \2"),
    (r"^Origin should be at the center of the (.+) \((.+) object\)$",
     lambda m: f"원점은 {_face(m.group(1))} 중심에 있어야 함 ({_mount(m.group(2))} 오브젝트)"),
    (r"^(.+): Bump height is exported as a normal map \(inaccurate\)$", r"\1: Bump 높이가 노멀 맵으로 나감 (부정확)"),
    (r"^(.+): (.+) baked into a texture on export$", r"\1: \2 → 내보낼 때 텍스처로 구움"),
    (r"^(.+): (.+) dropped on export \((.+)\)$", r"\1: \2 → 내보낼 때 빠짐 (\3)"),
    (r"^(.+): input is not exported$", r"\1: 내보내지 않는 입력"),
    (r"^(.+): only the Principled BSDF is exported$", r"\1: Principled BSDF만 내보내짐"),
    (r"^(.+) is exported as an approximation, use Principled BSDF$", r"\1는 근사치로 내보내짐, Principled BSDF를 쓰세요"),
    # Suggestions and info
    (r"^Move origin to the (.+)$", lambda m: f"원점을 {_face(m.group(1))}(으)로 이동"),
    (r"^Front (\S+), away from the wall$", r"정면 \1 (벽 반대쪽)"),
    (r"^Turn the front to (\S+)$", r"정면을 \1로 회전"),
    (r"^Front faces (\S+)$", r"정면이 \1을 향함"),
    (r"^Scale (.+) · (\w+)$", lambda m: f"스케일 {m.group(1)} · {tr(m.group(2).title()) if m.group(2) else ''}"),
    (r"^Set by hand · (.+)$", lambda m: f"직접 지정 · {_point(m.group(1))}"),
    (r"^On (.+)$", r"\1 위"),
    (r"^Floor plane · (\d+) object\(s\) on it$", r"바닥 · 위에 오브젝트 \1개"),
    (r"^Wall · (.+)$", r"벽 · \1"),
    (r"^(.+) · (\d+) instances$", lambda m: f"{tr_any(m.group(1))} · 인스턴스 {m.group(2)}개"),
    (r"^Front (\S+)$", r"정면 \1"), (r"^Front not set$", r"정면 미지정"),
    (r"^(\d+) items · (\d+) errors · (\d+) warnings$", r"항목 \1개 · 오류 \2 · 경고 \3"),
    (r"^(\d+) errors · (\d+) warnings$", r"오류 \1 · 경고 \2"),
    (r"^Next: (.+)  →$", lambda m: f"다음: {tr(m.group(1))}  →"),
    (r"^Renamed to (.+)$", r"이름 변경: \1"),
    (r"^(Grouped|Turned|Moved the origin of|Applied the scale of|Renamed) (\d+) item\(s\)$",
     lambda m: f"{ {'Grouped': '묶음', 'Turned': '회전', 'Moved the origin of': '원점 이동', 'Applied the scale of': '스케일 적용', 'Renamed': '이름 변경'}[m.group(1)]}: {m.group(2)}개"),
    (r"^GUIDs given to (\d+) object\(s\)$", r"GUID 부여: 오브젝트 \1개"),
    (r"^Front of (.+): (\S+) now faces (\S+)$", r"\1 정면: \2가 이제 \3을 향함"),
    (r"^Kept (\d+) item\(s\) as is$", r"현재대로 유지: \1개"),
    (r"^Origin of (.+): (.+) \(set by hand\)$", lambda m: f"{m.group(1)} 원점: {_point(m.group(2))} (직접 지정)"),
    (r"^Origin of (.+): checked by its mount again$", r"\1 원점: 다시 설치 위치 규칙으로 검사"),
    (r"^Normals of (.+): checked again$", r"\1 노멀: 다시 검사"),
    (r"^Mount: (.+)$", r"설치 위치: \1"),
    (r"^(Type|Material name|Color) added: (.+)$",
     lambda m: f"{ {'Type': '재질 종류', 'Material name': '표면 상태', 'Color': '색'}[m.group(1)]} 추가: {m.group(2)}"),
    (r"^Add a (.+) to the convention \(saved with Save Convention\)$",
     lambda m: f"{tr(m.group(1).title())}을(를) 컨벤션에 추가 (Save Convention으로 저장)"),
    (r"^Set origin here\n(.+)$", lambda m: f"여기를 원점으로\n{_point(m.group(1))}"),
    (r"^Set as front\n\((.+)\)$", r"정면으로 지정\n(\1)"),
    (r"^By mount \((\w+)\)$", lambda m: f"규칙 위치 ({_mount(m.group(1))})"),
    (r"^Click the side that is the front · front axis (\S+)$", r"정면인 면을 클릭 · 정면 축 \1"),
    (r"^(\S+)  \(the shader uses image textures\)$", r"\1  (셰이더가 이미지 텍스처를 씀)"),
    (r"^(\S+)  \(the shader uses no image textures\)$", r"\1  (셰이더가 이미지 텍스처를 안 씀)"),
    (r"^(.+)  \(used by another material: change the variant\)$", r"\1  (다른 머티리얼이 쓰는 이름: 번호를 바꾸세요)"),
    (r"^(\S+) \(set in the conventions\)$", r"\1 (컨벤션에서 설정)"),
    (r"^Auto \((\w+)\)$", lambda m: f"자동 ({_mount(m.group(1))})"),
    (r"^The local (\S+) side is the front \(or click a side in the preview\)$",
     r"로컬 \1 면이 정면 (미리보기에서 면을 클릭해도 됨)"),
    (r"^(.+)\n(\d+) errors · (\d+) warnings$", lambda m: f"{tr(m.group(1))}\n오류 {m.group(2)} · 경고 {m.group(3)}"),
    # Blender panel
    (r"^(\d) (\w+)$", lambda m: f"{m.group(1)} {tr(m.group(2))}"),
    (r"^Next: (.+)$", lambda m: f"다음: {tr(m.group(1))}"),
    (r"^(\d+) of (\d+) faces face the wrong way$", r"면 \2개 중 \1개가 잘못된 쪽을 향함"),
    (r"^Flip (\d+) faces?$", r"면 \1개 뒤집기"),
    (r"^Alike: (.+)$", r"비슷함: \1"),
    (r"^(\d+) materials follow the convention$", r"컨벤션에 맞는 머티리얼 \1개"),
    (r"^Texture file copied as (.+)$", r"텍스처 파일을 \1(으)로 복사함"),
    (r"^(.+)   \((\d+) objects( · alike)?\)$",
     lambda m: f"{m.group(1)}   (오브젝트 {m.group(2)}개{' · 비슷함' if m.group(3) else ''})"),
    (r"^(\d+) objects$", r"오브젝트 \1개"),
    (r"^Alike (\S+)$", r"비슷함 \1"),
    (r"^(.+) · alike (\S+)$", r"\1 · 비슷함 \2"),
    (r"^(\d+) object\(s\) use (.+) instead of (.+)$", r"오브젝트 \1개가 \3 대신 \2 사용"),
    (r"^Put (.+) on the (\d+) object\(s\) using (.+); (.+) is removed once nothing uses it$",
     r"\3을(를) 쓰는 오브젝트 \2개에 \1을(를) 씌움. 아무도 안 쓰게 된 \4은(는) 삭제"),
    (r"^(.+)\n(same values|nearly the same values) · (\d+) objects( · name to fix)?$",
     lambda m: f"{m.group(1)}\n{'값 같음' if m.group(2) == 'same values' else '값 거의 같음'} · 오브젝트 {m.group(3)}개"
               + (" · 이름 고쳐야 함" if m.group(4) else "")),
    (r"^Fixed the geometry of (\d+) (item|object)\(s\)$", r"지오메트리 고침: \1개"),
    (r"^Normals: (.+)$", lambda m: f"노멀: {tr(m.group(1).title()) if m.group(1) != 'auto' else '자동'}"),
    (r"^(outward|inward)( \(guessed\))?$", lambda m: ("바깥쪽" if m.group(1) == "outward" else "안쪽")
     + (" (추정)" if m.group(2) else "")),
    (r"^Type: (.+)$", lambda m: f"종류: {tr(m.group(1))}"),
    (r"^Used by: (.+)$", r"사용하는 오브젝트: \1"),
    (r"^Used in: (.+)$", r"사용하는 머티리얼: \1"),
    (r"^Instances: (\d+) objects share (.+)$", r"인스턴스: 오브젝트 \1개가 \2 공유"),
    (r"^Expected: front faces (\S+)$", r"규칙: 정면이 \1을 향함"),
    (r"^Expected: (.+)$", r"규칙: \1"),
    (r"^Group under (.+)$", r"\1 아래로 묶기"),
    # Status line reports
    (r"^(\d+) objects, (\d+) materials, (\d+) textures - (\d+) with issues(.*)$",
     lambda m: f"오브젝트 {m.group(1)}, 머티리얼 {m.group(2)}, 텍스처 {m.group(3)} - 문제 {m.group(4)}개"
               + (f" · {tr_any(m.group(5).lstrip(', '))}" if m.group(5) else "")),
    (r"^Grouped (\d+) item\(s\)$", r"묶음: \1개"), (r"^Moved (\d+) origin\(s\)$", r"원점 이동: \1개"),
    (r"^Applied the scale of (\d+) object\(s\)$", r"스케일 적용: \1개"), (r"^Turned (\d+) model\(s\)$", r"정면 회전: \1개"),
    (r"^Renamed (\d+) item\(s\)$", r"이름 변경: \1개"), (r"^GUIDs given to (\d+)$", r"GUID 부여: \1개"),
    (r"^Saved (.+)$", r"저장함: \1"), (r"^Could not read preset: (.+)$", r"프리셋을 읽을 수 없음: \1"),
    (r"^Ignored: (.+)$", r"무시함: \1"), (r"^Exported (\d+) rows$", r"\1행 내보냄"),
    (r"^Exported (\d+) objects$", r"오브젝트 \1개 내보냄"),
    (r"^Fix the errors first \((.+)\) or check 'Export Anyway'$",
     lambda m: f"먼저 오류를 고치세요 ({', '.join(tr(x.strip()) for x in m.group(1).split(','))}) 또는 'Export Anyway'를 켜세요"),
    (r"^Export failed: (.+)$", r"내보내기 실패: \1"),
    (r"^Exported (\d+) object\(s\) to (.+?)( \(baked (\d+) texture\(s\)\))?$",
     lambda m: f"오브젝트 {m.group(1)}개를 {m.group(2)}(으)로 내보냄" + (f" (텍스처 {m.group(4)}개 구움)" if m.group(3) else "")),
)]

_FACES = {"Closed": "닫힘", "Open": "열림", "faces agree with their neighbours": "이웃 면과 방향 일치",
          "bottom face": "아랫면", "top face": "윗면", "wall side face": "벽 쪽 옆면",
          "a side face (no wall within reach)": "옆면 (가까운 벽 없음)", "kept as is": "현재대로 유지"}
_MOUNTS = {"floor": "바닥", "wall": "벽", "ceiling": "천장", "floor, guessed": "바닥, 추정",
           "wall, guessed": "벽, 추정", "ceiling, guessed": "천장, 추정", "auto": "자동"}
_SLOT_KO = {"material name": "표면 상태", "color": "색", "variant number": "번호", "Prm/Tex": "Prm/Tex",
            "asset name": "에셋 이름", "part": "부위"}


def _face(text):
    return _FACES.get(text, text)


def _mount(text):
    return _MOUNTS.get(text, text)


def _slots(text):
    return ", ".join(_SLOT_KO.get(part.strip(), part.strip()) for part in text.split(","))


def _part(text):
    guessed = re.match(r"^(\w+) \(guessed\)$", text)
    if guessed:
        return f"{tr(guessed.group(1))} (추정)"
    return _FACES.get(text) or tr_any(text)


def _point(text):
    if text == "box center":
        return "상자 중심"
    words = {"bottom": "아래", "middle": "중간", "top": "위", "center": "중심", "corner": "꼭짓점", "edge": "모서리"}
    return " ".join(words.get(w, w) for w in text.split())


# MARK: translating

def tr(text):
    """Fixed text in the UI language."""
    if not text or not korean():
        return text
    return KO.get(text, text)


def tr_any(text):
    """Any text shown to people: the table first, then the message patterns, line by line for longer text.
    Names and codes in it stay as they are."""
    if not text or not korean():
        return text
    if text in KO:
        return KO[text]
    for pattern, replacement in _PATTERNS:
        match = pattern.match(text)
        if match:
            return replacement(match) if callable(replacement) else match.expand(replacement)
    if "\n" in text:
        return "\n".join(tr_any(line) for line in text.split("\n"))
    listed = re.match(r"^(\s*)(\S+)  ·  (.+)$", text)  # "  Met  ·  Metal" in the lists
    if listed:
        return f"{listed.group(1)}{listed.group(2)}  ·  {tr(listed.group(3))}"
    grouped = re.match(r"^(\s*)([^:]+): (.+)$", text)  # "  Finish & treatment: Painted, ..."
    if grouped and grouped.group(2) in KO:
        return f"{grouped.group(1)}{KO[grouped.group(2)]}: {grouped.group(3)}"
    if " · " in text:  # "Floor (guessed) · bottom face", "Normal · M_Wood_01_Tex": part by part
        return " · ".join(_part(part) for part in text.split(" · "))
    return text


def translate_widgets(root):
    """Translate the texts of a Qt widget and everything in it (labels, buttons, boxes, lists, tooltips).
    Text typed by people (line edits) and names in lists stay as they are."""
    if not korean():
        return
    from PySide6 import QtWidgets

    widgets = [root, *root.findChildren(QtWidgets.QWidget)]
    for widget in widgets:
        if widget.property("noTranslate"):
            continue
        tip = widget.toolTip()
        if tip:
            widget.setToolTip(tr_any(tip))
        if isinstance(widget, QtWidgets.QLabel) and widget.text():
            widget.setText(tr_any(widget.text()))
        elif isinstance(widget, QtWidgets.QAbstractButton) and widget.text():
            widget.setText(tr_any(widget.text().replace("&&", "&")).replace("&", "&&"))
        elif isinstance(widget, QtWidgets.QGroupBox):
            widget.setTitle(tr(widget.title()))
        elif isinstance(widget, QtWidgets.QLineEdit):
            widget.setPlaceholderText(tr(widget.placeholderText()))
        elif isinstance(widget, QtWidgets.QComboBox) and not widget.isEditable():
            for i in range(widget.count()):
                widget.setItemText(i, tr_any(widget.itemText(i)))
                tip = widget.itemData(i, 3)  # ToolTipRole
                if isinstance(tip, str) and tip:
                    widget.setItemData(i, tr_any(tip), 3)


# MARK: Blender panels

class Layout:
    """A UILayout whose labels, buttons and settings show in the UI language. Sub-layouts are wrapped too."""

    _SUB = {"row", "column", "box", "split", "column_flow", "grid_flow"}

    def __init__(self, layout):
        object.__setattr__(self, "_ui", layout)

    def __getattr__(self, name):
        attr = getattr(self._ui, name)
        if name in self._SUB:
            return lambda *args, **kwargs: Layout(attr(*args, **kwargs))
        if name in {"label", "operator", "prop", "prop_enum"} and korean():
            return getattr(self, "_" + name)
        return attr

    def __setattr__(self, name, value):
        setattr(self._ui, name, value)

    def _label(self, *args, text="", **kwargs):
        return self._ui.label(*args, text=tr_any(text), **kwargs)

    def _operator(self, idname, *args, text=None, **kwargs):
        if text is None:
            try:
                module, name = idname.split(".")
                text = getattr(getattr(bpy.ops, module), name).get_rna_type().name
            except (AttributeError, ValueError):
                text = None
        if text is not None:
            kwargs["text"] = tr_any(text)
        return self._ui.operator(idname, *args, **kwargs)

    def _prop(self, data, prop, *args, text=None, **kwargs):
        if text is None:
            try:
                text = data.bl_rna.properties[prop].name
            except (AttributeError, KeyError):
                text = None
        if text is not None:
            kwargs["text"] = tr_any(text)
        return self._ui.prop(data, prop, *args, **kwargs)

    def _prop_enum(self, data, prop, value, *args, text=None, **kwargs):
        if text is not None:
            kwargs["text"] = tr_any(text)
        return self._ui.prop_enum(data, prop, value, *args, **kwargs)
