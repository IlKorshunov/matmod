-- Частотные окна. Развёртывание каждого окна — альтернативный способ прочитать расписание.
SELECT json_build_object(
    'Старт внутри окна частот, рейсов', count(DISTINCT trip_id) FILTER (WHERE first_departure >= start_time AND first_departure < end_time),
    'При развёртывании окон, отправлений', sum(coalesce(ceil(extract(epoch FROM end_time - start_time) / headway_secs), 1))
) FROM trip_summary LEFT JOIN frequencies USING (trip_id);

SELECT json_build_object(
    'Исключение раньше начала календаря, записей', count(*)
) FROM calendar_dates JOIN calendar USING (service_id) WHERE date < start_date;

-- Время и расстояние между соседними остановками сравниваются в порядке поездки.
WITH legs AS (
    SELECT departure_time, departure_time - arrival_time AS dwell, row_number() OVER visits AS position,
           extract(epoch FROM arrival_time - lag(departure_time) OVER visits) AS travel_seconds,
           shape_dist_traveled - lag(shape_dist_traveled) OVER visits AS distance_km
    FROM stop_times WINDOW visits AS (PARTITION BY trip_id ORDER BY stop_sequence)
)
SELECT json_build_object(
    'Отрицательное время, перегонов', count(*) FILTER (WHERE travel_seconds < 0),
    'Отправление ровно в минуту, записей', count(*) FILTER (WHERE extract(second FROM departure_time) = 0),
    'Дольше 30 минут, перегонов', count(*) FILTER (WHERE travel_seconds > 1800),
    'Стоянка на первой остановке, рейсов', count(*) FILTER (WHERE position = 1 AND dwell > interval '0'),
    'Стоянка свыше 10 мин в пути, записей', count(*) FILTER (WHERE position > 1 AND dwell > interval '10 min'),
    'Скорость выше 90 км/ч, перегонов', count(*) FILTER (WHERE travel_seconds > 0 AND 3600 * distance_km > 90 * travel_seconds)
) FROM legs;

WITH source_order AS (
    SELECT trip_id, stop_sequence, lag(trip_id) OVER file_rows AS prev_trip, lag(stop_sequence) OVER file_rows AS prev_position
    FROM stop_times WINDOW file_rows AS (ORDER BY source_row)
)
SELECT json_build_object(
    'Сбой порядка у соседних строк рейса, записей', count(*)
) FROM source_order WHERE trip_id = prev_trip AND stop_sequence <= prev_position;

-- Для каждого направления сравниваем конечные одного представителя, выбранного по trip_id.
WITH endpoints AS (
    SELECT DISTINCT ON (route_id, direction_id) route_id, direction_id, first_stop, last_stop
    FROM trips JOIN trip_summary USING (trip_id) ORDER BY route_id, direction_id, trip_id COLLATE "C"
), routes_by_direction AS (
    SELECT route_id, count(*) AS directions, max(last_stop) FILTER (WHERE direction_id = 0) AS outward_end,
           max(first_stop) FILTER (WHERE direction_id = 1) AS return_start
    FROM endpoints GROUP BY route_id
)
SELECT json_build_object(
    'Одно направление, маршрутов', count(*) FILTER (WHERE directions = 1),
    'Разные встречные конечные, маршрутов', count(*) FILTER (WHERE btrim(outward.stop_name) <> btrim(return_stop.stop_name))
) FROM routes_by_direction LEFT JOIN stops AS outward ON outward.stop_id = outward_end
LEFT JOIN stops AS return_stop ON return_stop.stop_id = return_start;

SELECT json_build_object(
    'Лишние коды в одной точке, записей', count(*) - count(DISTINCT (stop_lat, stop_lon))
) FROM stops WHERE stop_lat IS NOT NULL AND stop_lon IS NOT NULL;
SELECT json_build_object(
    'Номер на табло повторяется, маршрутов', count(*)
) FROM routes
WHERE route_short_name IN (SELECT route_short_name FROM routes GROUP BY route_short_name HAVING count(*) > 1);
SELECT json_build_object(
    'Признак сбитой кодировки, агентств', count(*)
) FROM agency WHERE agency_name LIKE '%Ð%';
SELECT json_build_object(
    'Прибытие после 23:59:59, рейсов', count(*)
) FROM trip_summary WHERE last_arrival >= interval '24 hours';
SELECT json_build_object(
    'Меняются регистр или крайние пробелы, остановок', count(*)
) FROM stops
WHERE stop_name <> upper(btrim(stop_name) COLLATE "und-x-icu");
