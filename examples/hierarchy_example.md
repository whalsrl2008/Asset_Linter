# 아파트 에셋 하이어라키 예시

Blender의 Outliner에서 오브젝트의 **부모–자식 관계**를 표현한 예시입니다. 프로젝트의 기본 네이밍 컨벤션을 기준으로 작성했습니다.

```text
PRJ_Apartment01                         [Empty / IfcProject]
└── SITE_Complex01                      [Empty / IfcSite]
    └── BLDG_Dong101                    [Empty / IfcBuilding]
        └── LV_Floor12                  [Empty / IfcBuildingStorey]
            ├── SM_STR_Building01_Wall  [Mesh / IfcWall]
            └── SPC_Unit1203            [Empty / IfcSpace]
                ├── SPC_Living01        [Empty / IfcSpace]
                │   ├── SM_STR_Living01_Floor  [Mesh / IfcSlab]
                │   ├── SM_FUR_Sofa01          [Mesh / IfcFurniture]
                │   ├── SM_FUR_Table01         [Mesh / IfcFurniture]
                │   └── SM_LIT_CeilingLamp01   [Mesh]
                │       └── LGT_Point_CeilingLamp01  [Light]
                ├── SPC_Kitchen01       [Empty / IfcSpace]
                │   ├── SM_STR_Kitchen01_Floor [Mesh / IfcSlab]
                │   └── SM_APP_Refrigerator01  [Mesh / IfcElectricAppliance]
                └── SPC_Bed01           [Empty / IfcSpace]
                    ├── SM_STR_Bed01_Floor     [Mesh / IfcSlab]
                    └── SM_FUR_Bed01           [Mesh / IfcFurniture]
```

- `PRJ_` → `SITE_` → `BLDG_` → `LV_` → `SPC_` 순서로 프로젝트, 단지, 동, 층, 공간을 표현합니다. 세대 공간 아래에 개별 실을 둘 수 있습니다.
- 대괄호의 IFC 클래스는 오브젝트의 커스텀 프로퍼티 `ifc_class`를 뜻합니다. 클래스가 생략된 항목에는 실제 용도에 맞는 값을 지정합니다.
- Hierarchy 단계의 **Group**은 바닥 Plane마다 공간 Empty를 만들고 Plane과 그 위 오브젝트를 묶습니다. 예를 들어 `SM_STR_Living01_Floor`에서 `SPC_Living01`이 만들어집니다. 바닥과 오브젝트의 실제 위치 및 기존 부모 관계에 따라 결과가 달라집니다.
- 벽은 공간에 넣지 않고 별도로 처리합니다. 조명기구 메시의 Light 오브젝트는 해당 메시의 자식으로 둡니다.

자세한 규칙은 [Convention.md](../Convention.md)와 [README.md](../README.md)의 Hierarchy 단계 설명을 참고하세요.
