CREATE TABLE agency (
    agency_id text PRIMARY KEY,  -- Код агентства.
    agency_name text             -- Название агентства.
);

CREATE TABLE route_details (
    route_id text PRIMARY KEY,         -- Внутренний код маршрута.
    agency_id text REFERENCES agency,  -- Агентство, отвечающее за маршрут.
    route_short_name text,             -- Номер на табло.
    route_long_name text,              -- Полное название маршрута.
    route_type smallint,               -- 0 — трамвай, 3 — автобус, 11 — троллейбус.
    transport_type text                -- Вид транспорта.
);

CREATE TABLE calendar (
    service_id text PRIMARY KEY, -- ID расписания: связывает рейсы, дни работы и исключения.
    week_mask bit(7) NOT NULL,   -- 1 на соответствующей позиции означает, что рейс активен
    start_date date,             -- Первый день действия.
    end_date date                -- Последний день по записи фида.
);

CREATE TABLE calendar_dates (
    service_id text REFERENCES calendar,  -- Какой календарь меняется.
    date date,                            -- На какую дату действует исключение.
    exception_type smallint,              -- 1 — добавить обслуживание в этот день, 2 — отменить.
    PRIMARY KEY (service_id, date)
);

CREATE TABLE stops (
    stop_id text PRIMARY KEY,      -- Внутренний код остановки.
    stop_name text,                -- Название остановки.
    stop_lat numeric,              -- Широта.
    stop_lon numeric               -- Долгота.
);

CREATE TABLE shapes (
    shape_id text,                -- Код линии, общий для всех её точек.
    shape_pt_lat numeric,         -- Широта точки.
    shape_pt_lon numeric,         -- Долгота точки.
    shape_pt_sequence integer,    -- Порядок точек одной линии: соединяем 0 -> 1 -> 2.
    PRIMARY KEY (shape_id, shape_pt_sequence)
);

CREATE TABLE trips (
    route_id text REFERENCES route_details,  -- Код маршрута рейса; должен существовать в route_details.
    service_id text REFERENCES calendar,  -- По какому календарю ходит.
    trip_id text PRIMARY KEY,             -- Код конкретного рейса в расписании.
    direction_id smallint,                -- 0 или 1 — направление внутри маршрута. Конечные зависят от маршрута.
    shape_id text                         -- Код линии пути всего рейса в shapes.
);

CREATE TABLE frequencies (
    trip_id text REFERENCES trips,  -- К какому рейсу относится интервал.
    start_time interval,            -- Начало окна отправлений, включительно.
    end_time interval,              -- Конец окна отправлений, исключительно.
    headway_secs integer,           -- Интервал между отправлениями в секундах.
    exact_times smallint,           -- 0 — задана частота, 1 — отправления строго по указанному шагу.
    PRIMARY KEY (trip_id, start_time)
);

CREATE TABLE stop_times (
    trip_id text REFERENCES trips,                   -- Какой рейс посещает остановку.
    arrival_time interval,                           -- Время прибытия от начала суток обслуживания. Может быть позже 24:00.
    departure_time interval,                         -- Время отправления от начала тех же суток.
    stop_id text REFERENCES stops,                   -- На какой остановке происходит посещение.
    stop_sequence integer,                           -- Позиция остановки внутри этого рейса.
    shape_dist_traveled numeric,                     -- Расстояние вдоль линии пути от её начала до остановки.
    source_row bigint GENERATED ALWAYS AS IDENTITY,  -- Порядок записей из stop_times.txt.  
    PRIMARY KEY (trip_id, stop_sequence)
);
