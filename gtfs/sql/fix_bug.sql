-- Если конец раньше начала, считаем дату окончания неизвестной. Дату начала и исключения сохраняем.
UPDATE lab.calendar SET end_date = NULL WHERE end_date < start_date;

-- Геометрия. Если точек пути нет, оставляем рейс без линии. Его расписание можно использовать.
UPDATE lab.trips SET shape_id = NULL
WHERE shape_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM lab.shapes WHERE shapes.shape_id = trips.shape_id
      AND shapes.shape_pt_lat IS NOT NULL AND shapes.shape_pt_lon IS NOT NULL
);

-- Без остановок у рейса нельзя рассчитать ожидание или время поездки.
CREATE TEMP TABLE excluded_trips (trip_id text PRIMARY KEY);
INSERT INTO excluded_trips
SELECT trip_id FROM lab.trips
WHERE NOT EXISTS (SELECT 1 FROM lab.stop_times WHERE stop_times.trip_id = trips.trip_id);

-- При одинаковом расписании и всех окнах частот оставляем первый trip_id по коду.
INSERT INTO excluded_trips
WITH timetables AS (
    SELECT trip_id, array_agg((stop_id, arrival_time, departure_time) ORDER BY stop_sequence) AS visits
    FROM lab.stop_times GROUP BY trip_id
), trip_windows AS (
    SELECT trip_id, array_agg((start_time, end_time, headway_secs, exact_times) ORDER BY start_time) AS windows
    FROM lab.frequencies GROUP BY trip_id
)
SELECT unnest((array_agg(trip_id ORDER BY trip_id))[2:])
FROM lab.trips JOIN timetables USING (trip_id) LEFT JOIN trip_windows USING (trip_id)
GROUP BY route_id, direction_id, service_id, visits, windows
HAVING count(*) > 1;

-- Сначала удаляем зависимые записи этих рейсов, затем сами рейсы.
DELETE FROM lab.frequencies USING excluded_trips WHERE frequencies.trip_id = excluded_trips.trip_id;
DELETE FROM lab.stop_times USING excluded_trips WHERE stop_times.trip_id = excluded_trips.trip_id;
DELETE FROM lab.trips USING excluded_trips WHERE trips.trip_id = excluded_trips.trip_id;
DROP TABLE pg_temp.excluded_trips;

-- Приводим названия к верхнему регистру и убираем лишние пробелы. Каждый stop_id сохраняется.
UPDATE lab.stops SET stop_name = upper(btrim(regexp_replace(stop_name, '[[:space:]]+', ' ', 'g')) COLLATE "und-x-icu")
WHERE stop_name <> upper(btrim(regexp_replace(stop_name, '[[:space:]]+', ' ', 'g')) COLLATE "und-x-icu");

-- В фиде код 3 общий для автобусов и троллейбусов. Троллейбусам присваиваем код 11.
-- После нормализации вид уже хранится в справочнике transport_codes.
DO $$
BEGIN
    IF to_regclass('lab.transport_codes') IS NULL THEN
        UPDATE lab.route_details SET route_type = 11 WHERE transport_type = 'trolley' AND route_type = 3;
    END IF;
END $$;
