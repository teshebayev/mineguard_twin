# Техническое задание

## MineGuard Twin — цифровой двойник карьера с AI-диспетчером, CV-мониторингом бортов и контролем усталости водителя

---

# 1. Общая концепция

**MineGuard Twin** — это интеллектуальная система промышленной безопасности и оптимизации открытого карьера, которая объединяет три модуля:

1. **MineOps Twin**
   Цифровой двойник карьерной логистики на базе OpenMines: симуляция движения самосвалов, маршрутов, простоев, очередей, опасных сближений и энергопотребления.

2. **Slope/Road CV Monitor**
   CV-модуль на базе Orange Pi + camera для анализа борта карьера, уступов, карьерных дорог и визуальных аномалий: трещины, осыпи, камни на дороге, опасное приближение дороги к краю, размывы, деформации.

3. **Driver Fatigue CV Monitor**
   CV-модуль на базе Orange Pi + camera для контроля состояния водителя: микросон, закрытие глаз, частота моргания, направление взгляда, зевота, телефон, курение, ремень безопасности.

Все события из трех модулей поступают в **единый Web UI**, где диспетчер видит цифровой двойник, карту рисков, события с камер, рекомендации и KPI.

---

# 2. К каким кейсам относится решение

## Основные кейсы

### Кейс 06

**Система предупреждения опасных ситуаций при движении карьерного транспорта**

Закрывается модулем **MineOps Twin**:

* движение самосвалов;
* маршруты;
* опасное сближение техники;
* перегруженные участки;
* простои;
* предупреждения;
* рекомендации диспетчеру.

### Кейс 11

**Прогнозирование и оптимизация энергопотребления по этапам производства**

Закрывается модулем **MineOps Twin Energy Layer**:

* расчет расхода топлива;
* энергозатраты на рейс;
* простои с работающим двигателем;
* лишние километры;
* сравнение до/после оптимизации;
* рекомендации по снижению затрат.

### Кейс 05

**Интеллектуальный мониторинг и прогнозирование устойчивости бортов карьера**

Закрывается модулем **Slope/Road CV Monitor**:

* анализ геометрии борта;
* анализ дороги;
* поиск трещин;
* поиск осыпей;
* выделение опасных зон;
* риск-скоринг участка;
* передача риска в цифровой двойник.

### Кейс 12

**Разработка интеллектуальной системы контроля усталости и микросна**

Закрывается модулем **Driver Fatigue CV Monitor**:

* контроль глаз;
* микросон;
* направление взгляда;
* зевота;
* телефон;
* курение;
* ремень безопасности.

---

# 3. Цель проекта

Создать MVP-систему, которая демонстрирует, как цифровой двойник карьера может объединять:

* симуляцию карьерной логистики;
* расчет производственных и энергетических KPI;
* компьютерное зрение для мониторинга опасных участков борта и дороги;
* компьютерное зрение для контроля состояния водителя;
* единый журнал событий;
* визуальные предупреждения;
* рекомендации диспетчеру.

Главная идея:

```text
Симулятор карьера + камеры + AI-события = единый цифровой двойник безопасности и эффективности
```

---

# 4. Целевой результат MVP

На защите должно быть видно:

1. В Web UI запущена симуляция карьера.
2. На схеме двигаются самосвалы.
3. Система считает рейсы, простои, очереди, топливо и энергозатраты.
4. CV-модуль борта обнаруживает опасный участок.
5. Опасный участок появляется на цифровом двойнике.
6. Система предупреждает, что техника движется рядом с опасным бортом.
7. CV-модуль водителя фиксирует усталость или микросон.
8. Риск по технике повышается.
9. Система предлагает действие: изменить маршрут, снизить скорость, остановить технику или отправить специалиста.
10. Web UI показывает эффект “до/после оптимизации”.

---

# 5. Общая архитектура

```text
                    ┌─────────────────────────┐
                    │      Web UI Dashboard    │
                    │ Streamlit / React / Vue  │
                    └────────────┬────────────┘
                                 │
                    ┌────────────▼────────────┐
                    │      Backend API         │
                    │ FastAPI / Flask          │
                    └────────────┬────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
┌───────▼────────┐      ┌────────▼─────────┐      ┌───────▼─────────┐
│ MineOps Twin   │      │ Slope/Road CV    │      │ Driver CV       │
│ OpenMines      │      │ Orange Pi Camera │      │ Orange Pi Camera│
│ Simulation     │      │                  │      │                 │
└───────┬────────┘      └────────┬─────────┘      └───────┬─────────┘
        │                        │                        │
        └──────────────┬─────────┴──────────────┬─────────┘
                       │                        │
              ┌────────▼─────────┐     ┌────────▼─────────┐
              │ Event Storage    │     │ Evidence Storage │
              │ SQLite / Postgres│     │ Images / Frames  │
              └──────────────────┘     └──────────────────┘
```

---

# 6. Модуль 1 — MineOps Twin

## 6.1 Назначение

Модуль **MineOps Twin** предназначен для симуляции карьерной логистики, движения самосвалов, очередей, простоев, маршрутов, опасных ситуаций и энергопотребления.

В качестве базового симуляционного окружения используется **OpenMines**. OpenMines описывает себя как Python-based simulation environment для truck dispatching в mining operations, поддерживает моделирование различных mining scenarios, пользовательские события и сравнение dispatching-алгоритмов.

---

## 6.2 Что берем из OpenMines

OpenMines уже поддерживает:

* конфигурацию карьера через JSON;
* описание mine;
* load sites;
* dump sites;
* charging site;
* road network;
* trucks;
* dispatch algorithms;
* запуск симуляции;
* сохранение simulation ticks;
* визуализацию результатов.

В документации OpenMines указано, что конфигурация карьера создается через JSON, а примеры конфигураций находятся в папке `openmines/src/conf/`. Также в конфигурации можно задавать типы диспетчеров, самосвалы, их количество, вместимость и скорость.

---

## 6.3 Объекты модуля

### Основные объекты

```text
Mine
LoadSite
Shovel
DumpSite
Dumper
Truck
Road
Dispatcher
Route
SafetyZone
EnergyProfile
```

OpenMines уже содержит основные сущности: `Mine`, `LoadSite`, `DumpSite`, `ChargingSite`, `Road`, `Dispatcher`, `Truck`, а также показатели вроде `produced_tons` и `service_count`.

---

## 6.4 Функциональные требования

### 6.4.1 Симуляция движения

Система должна моделировать:

* движение самосвалов от точки стоянки к месту погрузки;
* погрузку у экскаватора;
* движение к точке разгрузки;
* разгрузку;
* возврат;
* очереди;
* простои;
* загруженность маршрутов;
* перегрузку конкретных участков дороги.

### 6.4.2 Диспетчеризация

Система должна поддерживать два режима:

#### Режим 1. Baseline

Используются стандартные dispatch-алгоритмы OpenMines:

* NaiveDispatcher;
* RandomDispatcher;
* NearestDispatcher;
* FixedGroupDispatcher;
* SPTFDispatcher;
* SQDispatcher.

OpenMines позволяет подключать собственный dispatch-алгоритм через наследование от `BaseDispatcher` и реализацию методов `give_init_order`, `give_haul_order`, `give_back_order`.

#### Режим 2. Smart Dispatcher

Разрабатывается собственный алгоритм:

```text
EnergyAwareSafetyDispatcher
```

Он должен учитывать:

* расстояние до точки погрузки;
* очередь у экскаватора;
* очередь у разгрузки;
* прогноз времени рейса;
* расход топлива;
* простой техники;
* наличие опасных зон;
* события от CV-модулей;
* состояние водителя.

---

## 6.5 Энергетический слой

### Назначение

Добавить к OpenMines расчет энергопотребления и расхода топлива.

### Показатели

Система должна считать:

```text
fuel_loaded_trip
fuel_empty_trip
fuel_idle
fuel_total
energy_kwh_equivalent
extra_distance_km
idle_time_with_engine_on
co2_equivalent_optional
```

### Расчет топлива

Для MVP допускается расчет по упрощенной формуле:

```text
fuel_total =
    loaded_distance_km * loaded_consumption_l_per_km
  + empty_distance_km * empty_consumption_l_per_km
  + idle_time_hours * idle_consumption_l_per_hour
```

Где:

```text
loaded_distance_km — расстояние с грузом
empty_distance_km — расстояние без груза
idle_time_hours — простой с работающим двигателем
loaded_consumption_l_per_km — расход с грузом
empty_consumption_l_per_km — расход без груза
idle_consumption_l_per_hour — расход на холостом ходу
```

Все коэффициенты должны задаваться через конфигурационный файл.

### Пример конфигурации

```json
{
  "energy_profile": {
    "truck_type": "mining_dump_truck",
    "loaded_consumption_l_per_km": 2.8,
    "empty_consumption_l_per_km": 1.7,
    "idle_consumption_l_per_hour": 12.0,
    "fuel_to_energy_kwh_coeff": 9.7
  }
}
```

Для MVP коэффициенты могут быть демонстрационными. В промышленной версии они должны быть заменены на реальные данные по технике.

---

## 6.6 Safety layer

Модуль должен определять опасные ситуации:

```text
1. Самосвал движется через опасный участок.
2. Самосвалы находятся слишком близко друг к другу.
3. Маршрут перегружен.
4. Самосвал долго простаивает.
5. Водитель самосвала имеет высокий fatigue score.
6. Рядом с маршрутом обнаружена осыпь или трещина.
7. Участок дороги закрыт из-за CV-события.
```

### Пример события

```json
{
  "event_type": "dangerous_route",
  "source_module": "mineops_twin",
  "equipment_id": "TRUCK-04",
  "route_id": "ROUTE-02",
  "risk_level": "high",
  "description": "Truck-04 is approaching a high-risk slope section",
  "recommendation": "Reroute truck to ROUTE-04"
}
```

---

## 6.7 Выходные данные модуля

Модуль должен передавать в общий Web UI:

```text
truck_id
truck_status
current_route
current_position
current_speed
current_load
current_driver
cycle_time
idle_time
queue_time
fuel_consumption
energy_consumption
risk_level
recommendation
```

---

## 6.8 KPI модуля

```text
Производственные KPI:
- completed_trips
- produced_tons
- average_cycle_time
- queue_wait_time
- truck_idle_time
- shovel_idle_time

Энергетические KPI:
- total_fuel_liters
- fuel_per_ton
- idle_fuel_liters
- extra_distance_km
- energy_kwh_equivalent

Safety KPI:
- dangerous_proximity_count
- route_risk_events
- driver_fatigue_on_route_count
- blocked_route_count
- high_risk_trip_count
```

---

## 6.9 Сравнение до/после оптимизации

Система должна показывать два сценария:

```text
Baseline:
- обычная диспетчеризация
- без учета опасных зон
- без учета усталости водителя
- без учета энергопотребления

Optimized:
- учет очередей
- учет расстояний
- учет простоев
- учет топлива
- учет опасных зон
- учет fatigue score водителя
```

### Пример вывода

```text
До оптимизации:
- 128 рейсов
- 9 800 литров топлива
- 16 часов простоя
- 42 safety-события

После оптимизации:
- 141 рейс
- 8 950 литров топлива
- 11 часов простоя
- 23 safety-события
```

---

# 7. Модуль 2 — Slope/Road CV Monitor

## 7.1 Назначение

Модуль предназначен для анализа изображения или видеопотока борта карьера и карьерной дороги с помощью компьютерного зрения.

Цель — выявлять визуальные признаки риска:

* трещины;
* осыпи;
* камни на дороге;
* разрушение дорожного полотна;
* опасное расстояние от дороги до края;
* размывы;
* влажные зоны;
* изменение контура борта;
* потенциальные зоны обрушения.

---

## 7.2 Аппаратная часть

Для MVP используется:

```text
Orange Pi + Camera
```

Рекомендуемый состав:

```text
- Orange Pi 5 / Orange Pi 5 Plus / аналогичная плата
- USB Camera или CSI Camera
- при возможности — ИК-камера или wide-angle camera
- питание
- корпус
- Wi-Fi/Ethernet
```

Если на Orange Pi не получится стабильно запустить inference, допускается режим:

```text
Orange Pi = edge camera node
Central server/laptop = AI inference
```

То есть Orange Pi снимает кадры и отправляет их на backend, а модель работает на ноутбуке. Для хакатона это безопаснее.

---

## 7.3 Варианты реализации CV

### Вариант A — быстрый MVP без обучения

Использовать:

```text
OpenCV + классические алгоритмы + ручные зоны риска
```

Функции:

* выделение линии дороги;
* выделение края уступа;
* поиск контрастных трещин;
* поиск камней/обломков;
* сравнение текущего кадра с эталонным;
* ручное подтверждение опасной зоны.

Плюс:

* быстро реализуется;
* хорошо работает для демо.

Минус:

* ниже точность;
* много зависит от качества изображения.

---

### Вариант B — YOLO/segmentation

Использовать:

```text
YOLO11n / YOLOv8n
YOLO11n-seg / YOLOv8n-seg
```

YOLO11 позиционируется Ultralytics как модель с хорошим балансом accuracy, speed и efficiency, а версия YOLO11m, по документации, использует меньше параметров, чем YOLOv8m, при улучшенной точности на COCO.

Для хакатона лучше брать маленькие модели:

```text
YOLO11n
YOLOv8n
YOLOv8n-seg
YOLO11n-seg
```

Классы для дообучения:

```text
crack
rockfall
loose_rock
road_damage
wet_zone
erosion
dangerous_edge
road_boundary
slope_face
berm
```

---

### Вариант C — гибридный

Для MVP рекомендуется гибрид:

```text
YOLO / segmentation + OpenCV rules + ручное подтверждение
```

То есть модель выделяет объекты/аномалии, а бизнес-логика считает риск.

---

## 7.4 Датасеты для модуля Slope/Road CV

### 1. RDD2022

Использовать для дорожных повреждений:

* трещины;
* potholes;
* transverse cracks;
* longitudinal cracks;
* alligator cracks.

RDD2022 содержит 47 420 изображений дорог из шести стран и более 55 000 аннотированных повреждений, включая longitudinal cracks, transverse cracks, alligator cracks и potholes.

### 2. Crack500 / DeepCrack / GAPs384

Использовать для сегментации трещин. В работе EfficientCrackNet эти датасеты используются как benchmark для crack segmentation, а сама модель описана как легковесная: 0.26M параметров и 0.483 GFLOPs.

### 3. Собственный датасет

Так как специфических открытых датасетов именно по бортам карьера мало, нужно заложить сбор собственного датасета:

```text
Источники:
- фото карьера;
- видео с дрона;
- фото дорог;
- видео с Orange Pi;
- открытые изображения open-pit mines для демо.

Классы:
- crack
- rockfall
- slope
- road
- road_edge
- loose_rock
- wet_zone
- unsafe_area
```

Разметка:

```text
Label Studio / CVAT / Roboflow
```

Формат:

```text
YOLO detection
YOLO segmentation
COCO segmentation
```

---

## 7.5 Логика риск-скоринга

Система должна рассчитывать риск участка:

```text
slope_risk_score =
    0.25 * crack_score
  + 0.20 * rockfall_score
  + 0.15 * road_damage_score
  + 0.15 * dangerous_edge_score
  + 0.10 * wet_zone_score
  + 0.10 * change_detection_score
  + 0.05 * traffic_exposure_score
```

Где:

```text
crack_score — наличие/размер/количество трещин
rockfall_score — наличие осыпей и камней
road_damage_score — повреждения дороги
dangerous_edge_score — дорога близко к краю
wet_zone_score — влажность/размыв
change_detection_score — изменение относительно прошлого кадра
traffic_exposure_score — сколько техники проходит рядом
```

---

## 7.6 Уровни риска

```text
0–30: Низкий риск
31–60: Средний риск
61–80: Высокий риск
81–100: Критический риск
```

---

## 7.7 Выходные события

```json
{
  "event_type": "slope_anomaly",
  "source_module": "slope_cv",
  "camera_id": "SLOPE-CAM-01",
  "section_id": "SLOPE-NORTH-02",
  "risk_score": 78,
  "risk_level": "high",
  "detected_objects": ["crack", "rockfall", "road_damage"],
  "description": "Detected cracks and loose rocks near haul road",
  "recommendation": "Mark route as high-risk and inspect section",
  "evidence_path": "evidence/slope_2026_07_07_001.jpg"
}
```

---

## 7.8 Требования к визуализации

В Web UI модуль должен показывать:

* исходный кадр;
* кадр с выделенными зонами;
* список найденных аномалий;
* risk score;
* рекомендацию;
* связь с маршрутом в цифровом двойнике.

---

# 8. Модуль 3 — Driver Fatigue CV Monitor

## 8.1 Назначение

Модуль предназначен для контроля состояния водителя через камеру в кабине.

Он должен определять:

* закрытие глаз;
* микросон;
* частоту моргания;
* зевоту;
* направление взгляда;
* поворот головы;
* использование телефона;
* курение;
* отсутствие ремня безопасности.

---

## 8.2 Аппаратная часть

Для MVP используется:

```text
Orange Pi + Camera
```

Рекомендуемый состав:

```text
- Orange Pi
- USB Camera / IR Camera
- крепление камеры в кабине
- локальный lightweight inference
- передача событий в Web UI
```

Для демо можно использовать обычную веб-камеру ноутбука, а Orange Pi представить как edge-устройство.

---

## 8.3 Базовая модель для усталости

Для MVP рекомендуется использовать:

```text
MediaPipe Face Landmarker + OpenCV + правила EAR/PERCLOS
```

MediaPipe Face Landmarker поддерживает работу с изображениями, видео и live video feed, а на выходе дает face mesh, blendshape scores и координаты facial landmarks. Модельный пакет MediaPipe Face Landmarker включает face detection, face mesh и blendshape prediction, а face mesh выдает 478 трехмерных facial landmarks.

---

## 8.4 Метрики усталости

### EAR — Eye Aspect Ratio

Используется для определения закрытых глаз.

```text
Если EAR ниже порога N кадров подряд → глаза закрыты
```

### PERCLOS

```text
PERCLOS = доля времени, когда глаза закрыты
```

Используется для оценки микросна и общей усталости.

### MAR — Mouth Aspect Ratio

Используется для определения зевоты.

### Head Pose

Используется для определения направления головы.

### Gaze Direction

Используется для определения отвлечения взгляда.

---

## 8.5 Логика определения событий

### Событие 1. Усталость

```text
Условия:
- частое моргание;
- снижение EAR;
- повышенный PERCLOS;
- зевота.

Риск:
Средний
```

### Событие 2. Микросон

```text
Условия:
- глаза закрыты больше 1.5–2 секунд;
- голова опущена;
- нет реакции.

Риск:
Высокий / Критический
```

### Событие 3. Отвлечение взгляда

```text
Условия:
- водитель смотрит в сторону больше 2–3 секунд;
- взгляд направлен вниз;
- голова повернута от дороги.

Риск:
Средний / Высокий
```

### Событие 4. Телефон

```text
Условия:
- обнаружен объект phone рядом с рукой/головой;
- водитель смотрит вниз;
- объект удерживается несколько кадров подряд.

Риск:
Высокий
```

### Событие 5. Курение

```text
Условия:
- обнаружен объект cigarette;
- рука возле рта;
- повторяется в течение нескольких кадров.

Риск:
Средний / Высокий
```

### Событие 6. Ремень безопасности

```text
Условия:
- ремень не обнаружен;
- техника находится в движении.

Риск:
Высокий
```

---

## 8.6 Модели для телефона, сигареты и ремня

Для detection-задач использовать:

```text
YOLO11n / YOLOv8n
```

Классы:

```text
phone
cigarette
seatbelt
no_seatbelt
driver
hand
face
```

Для телефона можно начать с pre-trained COCO-модели, так как класс cell phone обычно есть в COCO. Для сигареты и ремня, скорее всего, потребуется дообучение на своем небольшом датасете.

---

## 8.7 Датасеты для Driver CV

### 1. NTHU Driver Drowsiness Detection Dataset

Использовать как референс для усталости и микросна. В исследованиях по driver drowsiness detection NTHU-DDD часто используется для оценки моделей, в том числе в работах со spatio-temporal features и condition-adaptive representation learning.

### 2. YawDD

Использовать для детекции зевоты. Исследования на YawDD рассматривают yawning как один из ключевых признаков drowsiness, вместе с закрытием глаз, морганием и nodding.

### 3. Собственный датасет

Для хакатона лучше быстро собрать свой датасет:

```text
Сценарии:
- нормальное состояние;
- закрытые глаза;
- зевота;
- взгляд вниз;
- взгляд в сторону;
- телефон в руке;
- телефон возле уха;
- курение;
- ремень есть;
- ремня нет.
```

Разметка:

```text
YOLO boxes:
- phone
- cigarette
- seatbelt
- no_seatbelt
- hand
```

Для усталости можно не размечать весь датасет, а использовать rule-based подход через landmarks.

---

## 8.8 Выходные события

```json
{
  "event_type": "driver_fatigue",
  "source_module": "driver_cv",
  "camera_id": "CABIN-CAM-TRUCK-04",
  "equipment_id": "TRUCK-04",
  "driver_id": "DRIVER-02",
  "fatigue_score": 86,
  "risk_level": "critical",
  "detected_signals": ["eyes_closed", "head_down", "high_perclos"],
  "description": "Possible microsleep detected",
  "recommendation": "Stop truck and notify dispatcher",
  "evidence_path": "evidence/driver_2026_07_07_001.jpg"
}
```

---

# 9. Единый Web UI

## 9.1 Назначение

Web UI должен объединить все модули в один интерфейс, чтобы жюри увидело не отдельные алгоритмы, а полноценную систему.

---

## 9.2 Основные экраны

### Экран 1. Digital Twin Dashboard

Отображает:

* схему карьера;
* движение самосвалов;
* маршруты;
* опасные зоны;
* загруженность маршрутов;
* статусы техники;
* KPI по производству;
* KPI по энергии;
* KPI по safety.

### Экран 2. Simulation Control

Функции:

* запустить OpenMines simulation;
* выбрать baseline dispatcher;
* выбрать smart dispatcher;
* сравнить результаты;
* посмотреть production curve;
* посмотреть fuel curve;
* посмотреть safety events.

### Экран 3. Slope/Road CV

Функции:

* подключить камеру;
* загрузить фото/видео;
* запустить анализ;
* показать bounding boxes / masks;
* показать risk score;
* отправить событие в цифровой двойник.

### Экран 4. Driver CV

Функции:

* подключить камеру;
* показать лицо водителя;
* показать EAR/PERCLOS/fatigue score;
* показать detected violations;
* отправить событие в цифровой двойник.

### Экран 5. Event Center

Функции:

* общий журнал событий;
* фильтр по модулю;
* фильтр по уровню риска;
* фильтр по технике;
* фильтр по водителю;
* просмотр evidence-кадра;
* статус обработки события.

---

## 9.3 Карточки KPI

```text
Production:
- Completed Trips
- Produced Tons
- Average Cycle Time
- Truck Idle Time

Energy:
- Total Fuel
- Fuel per Ton
- Idle Fuel
- Extra Distance

Safety:
- Active High-Risk Zones
- Driver Fatigue Events
- Dangerous Route Events
- Critical Alerts
```

---

## 9.4 “Вау-эффект” для жюри

Главный сценарий Web UI:

```text
1. Запускается симуляция OpenMines.
2. На карте двигаются самосвалы.
3. Один маршрут проходит рядом с бортом.
4. Slope CV обнаруживает осыпь/трещину.
5. В цифровом двойнике участок дороги становится красным.
6. AI-диспетчер перестраивает маршрут.
7. Система показывает снижение риска и изменение расхода топлива.
8. Водитель одного самосвала показывает признаки микросна.
9. Система повышает уровень риска до критического.
10. Диспетчер получает рекомендацию остановить технику.
```

---

# 10. Backend API

## 10.1 Основные endpoints

```text
POST /api/simulation/start
POST /api/simulation/stop
GET  /api/simulation/state
GET  /api/simulation/kpi

POST /api/events
GET  /api/events
GET  /api/events/{event_id}

POST /api/slope/analyze
POST /api/driver/analyze

GET  /api/equipment
GET  /api/routes
POST /api/routes/{route_id}/block
POST /api/routes/{route_id}/unblock

GET  /api/recommendations
POST /api/recommendations/{id}/accept
```

---

## 10.2 Единый формат события

```json
{
  "event_id": "EVT-000001",
  "event_time": "2026-07-07T16:30:00",
  "source_module": "slope_cv",
  "event_type": "slope_anomaly",
  "risk_level": "high",
  "risk_score": 78,
  "equipment_id": "TRUCK-04",
  "driver_id": "DRIVER-02",
  "route_id": "ROUTE-02",
  "section_id": "SLOPE-NORTH-02",
  "description": "Detected rockfall near haul road",
  "recommendation": "Block route and reroute trucks",
  "evidence_path": "evidence/frame_001.jpg",
  "status": "new"
}
```

---

# 11. Хранилище данных

## 11.1 Для MVP

Использовать:

```text
SQLite
CSV/JSON logs
local evidence folder
```

## 11.2 Таблицы

### `events`

```text
event_id
event_time
source_module
event_type
risk_level
risk_score
equipment_id
driver_id
route_id
section_id
description
recommendation
evidence_path
status
```

### `equipment_state`

```text
equipment_id
equipment_type
current_route
current_position_x
current_position_y
speed
status
driver_id
risk_level
```

### `simulation_kpi`

```text
run_id
dispatcher_name
completed_trips
produced_tons
avg_cycle_time
truck_idle_time
total_fuel
fuel_per_ton
safety_events_count
```

### `routes`

```text
route_id
route_name
from_point
to_point
distance_km
status
risk_level
blocked_reason
```

### `drivers`

```text
driver_id
driver_name
equipment_id
fatigue_score
last_event_time
status
```

---

# 12. Рекомендованный стек

## Backend

```text
Python
FastAPI
SQLite / PostgreSQL
Pandas
NumPy
OpenMines
```

## Simulation

```text
OpenMines
Custom Dispatcher
Energy Layer
Safety Layer
```

## CV

```text
OpenCV
Ultralytics YOLO
MediaPipe
NumPy
ONNX / RKNN optional
```

Ultralytics поддерживает экспорт моделей в разные форматы для deployment, включая ONNX, OpenVINO, TensorRT, CoreML, TFLite и другие.

## Web UI

```text
Streamlit для MVP
Plotly для графиков
OpenCV frames viewer
Folium / Plotly map
```

## Edge

```text
Orange Pi
USB/CSI camera
Python edge agent
REST/MQTT/WebSocket event sender
```

---

# 13. Структура проекта

```text
mineguard-twin/
│
├── app/
│   ├── main.py
│   ├── pages/
│   │   ├── 01_dashboard.py
│   │   ├── 02_simulation.py
│   │   ├── 03_slope_cv.py
│   │   ├── 04_driver_cv.py
│   │   └── 05_events.py
│
├── backend/
│   ├── api.py
│   ├── database.py
│   ├── schemas.py
│   └── event_service.py
│
├── simulation/
│   ├── openmines_adapter.py
│   ├── energy_layer.py
│   ├── safety_layer.py
│   ├── smart_dispatcher.py
│   └── configs/
│       └── demo_mine.json
│
├── cv_slope/
│   ├── camera_agent.py
│   ├── detect_slope.py
│   ├── risk_score.py
│   └── models/
│
├── cv_driver/
│   ├── camera_agent.py
│   ├── fatigue_detector.py
│   ├── violation_detector.py
│   └── models/
│
├── data/
│   ├── evidence/
│   ├── demo_videos/
│   └── datasets/
│
├── requirements.txt
└── README.md
```

---

# 14. План MVP на 2 дня

## День 1

### Блок 1. Web UI

```text
- поднять Streamlit
- сделать главный dashboard
- сделать страницу events
- сделать карточки KPI
```

### Блок 2. OpenMines simulation

```text
- установить OpenMines
- запустить demo config
- получить simulation ticks/result JSON
- написать adapter для чтения результата
- показать движение техники в UI
```

OpenMines можно установить через `pip install openmines`, а запуск симуляции выполняется через команду `openmines -f <config_file>` или `openmines run -f <config_file>`.

### Блок 3. Energy Layer

```text
- добавить расчет топлива
- добавить расчет idle fuel
- добавить fuel per ton
- добавить сравнение baseline vs optimized
```

### Блок 4. Slope CV MVP

```text
- сделать загрузку фото
- сделать базовое выделение аномалий
- добавить ручное/авто выделение опасной зоны
- рассчитать risk score
- отправить событие в event center
```

---

## День 2

### Блок 5. Driver CV MVP

```text
- подключить webcam
- определить лицо через MediaPipe
- посчитать EAR/PERCLOS
- определить закрытые глаза
- определить микросон
- отправить событие в event center
```

### Блок 6. Интеграция

```text
- связать slope event с маршрутом
- сделать блокировку маршрута
- сделать reroute recommendation
- связать driver event с truck
- повысить risk level техники
```

### Блок 7. Demo сценарий

```text
- подготовить демо-видео борта/дороги
- подготовить демо с камерой водителя
- подготовить сценарий baseline vs optimized
- подготовить финальный dashboard
```

---

# 15. Критерии приемки MVP

MVP считается готовым, если:

1. Web UI запускается локально.
2. В UI отображается цифровой двойник карьера.
3. OpenMines simulation запускается и результат отображается в UI.
4. Есть baseline и optimized scenario.
5. Считается расход топлива.
6. Считается простой с работающим двигателем.
7. Считается fuel per ton.
8. CV-модуль борта создает событие риска.
9. CV-модуль водителя создает событие усталости/микросна.
10. Все события попадают в единый event center.
11. Опасный участок влияет на маршрут в цифровом двойнике.
12. Усталость водителя влияет на risk level техники.
13. Система показывает рекомендацию диспетчеру.
14. Есть демонстрация “до/после оптимизации”.
15. Есть evidence-кадры по CV-событиям.

---

# 16. Что не входит в MVP

Чтобы не перегрузить хакатон, в MVP не входит:

```text
- полноценная 3D-модель карьера;
- точный геомеханический расчет устойчивости;
- промышленная интеграция с GPS;
- интеграция с реальными диспетчерскими системами;
- обучение больших моделей с нуля;
- real-time Kafka pipeline;
- промышленная авторизация;
- мобильное приложение;
- точный расчет CO2 по стандартам ESG;
- сертифицированная система остановки техники.
```

Важно позиционировать MVP как:

```text
Decision Support System
```

То есть система поддержки принятия решений, а не автоматическая система управления безопасностью.

---

# 17. Основные риски проекта

## Риск 1. OpenMines сложно интегрировать за 2 дня

Решение:

```text
- сначала запускать OpenMines отдельно;
- читать готовый result JSON;
- в UI показывать replay симуляции;
- кастомный dispatcher добавить только если останется время.
```

## Риск 2. Orange Pi не потянет модели

Решение:

```text
- Orange Pi использовать как camera node;
- inference запускать на ноутбуке;
- для защиты объяснить edge deployment roadmap.
```

## Риск 3. Нет хорошего датасета по бортам карьера

Решение:

```text
- использовать RDD2022 для дорожных повреждений;
- использовать crack datasets для трещин;
- собрать небольшой свой demo dataset;
- добавить ручное подтверждение опасной зоны.
```

## Риск 4. Телефон/сигарета/ремень не будут стабильно определяться

Решение:

```text
- в MVP обязательно сделать микросон через landmarks;
- телефон сделать через YOLO COCO;
- сигарету/ремень оставить как optional custom detector.
```

---

# 18. Презентационный сценарий

## Сценарий для жюри

```text
1. Показываем цифровой двойник карьера.
2. Запускаем baseline simulation.
3. Видим маршруты, самосвалы, топливо и простои.
4. Загружаем кадр борта карьера.
5. CV-модуль находит трещину/осыпь рядом с дорогой.
6. В цифровом двойнике участок становится опасным.
7. AI-диспетчер предлагает изменить маршрут.
8. Запускаем optimized scenario.
9. Видим снижение риска и расхода топлива.
10. Включаем камеру водителя.
11. Система фиксирует микросон.
12. Truck получает critical risk.
13. Диспетчер получает рекомендацию остановить технику.
```

---

# 19. Короткое описание продукта

**MineGuard Twin** — это цифровой двойник карьера, который объединяет симуляцию движения карьерного транспорта, расчет энергопотребления, компьютерное зрение для анализа бортов и контроль усталости водителей. Система выявляет опасные участки, фиксирует микросон и нарушения в кабине, связывает события с маршрутом техники и выдает диспетчеру рекомендации по снижению риска и оптимизации работы.

---

# 20. Главная фишка проекта

Главная фишка — не отдельный CV-детектор и не просто симулятор, а связь событий:

```text
CV обнаружил опасность на борту
        ↓
Цифровой двойник понял, какая техника едет рядом
        ↓
AI-диспетчер пересчитал маршрут
        ↓
Система показала экономию топлива и снижение риска
```

И второй сценарий:

```text
Камера заметила микросон водителя
        ↓
Truck получил высокий risk score
        ↓
Если truck едет рядом с опасным бортом — риск стал критическим
        ↓
Диспетчер получил рекомендацию остановить технику
```

Именно эта связка даст “вау-эффект” на хакатоне.
