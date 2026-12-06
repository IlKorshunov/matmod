-- Какие календари заканчиваются раньше, чем начинаются?
SELECT service_id, start_date, end_date, count(*) OVER () AS affected
FROM calendar WHERE end_date < start_date ORDER BY service_id LIMIT 3;

-- У каких рейсов нет ни одной остановки в расписании?
SELECT trips.trip_id, trips.route_id, count(*) OVER () AS affected FROM trips
WHERE NOT EXISTS (SELECT 1 FROM stop_times WHERE stop_times.trip_id = trips.trip_id) ORDER BY trips.trip_id LIMIT 3;

-- У каких рейсов совпадают расписание на всех остановках и все окна частот?
-- Допускаем одновременный выезд нескольких машин. Для расчёта ожидания это одно отправление.
WITH timetables AS (
    SELECT trip_id, array_agg((stop_id, arrival_time, departure_time) ORDER BY stop_sequence) AS visits
    FROM stop_times GROUP BY trip_id
), trip_windows AS (SELECT trip_id, array_agg((start_time, end_time, headway_secs, exact_times) ORDER BY start_time) AS windows FROM frequencies GROUP BY trip_id)
SELECT array_agg(trip_id ORDER BY trip_id) AS trip_ids
FROM trips JOIN timetables USING (trip_id) LEFT JOIN trip_windows USING (trip_id)
GROUP BY route_id, direction_id, service_id, visits, windows
HAVING count(*) > 1
ORDER BY trip_ids;

-- У каких остановок меняется название после выравнивания регистра и пробелов?
WITH names AS (SELECT stop_id, stop_name, upper(btrim(regexp_replace(stop_name, '[[:space:]]+', ' ', 'g')) COLLATE "und-x-icu") AS normalized FROM stops)
SELECT stop_id, stop_name, normalized, count(*) OVER () AS affected
FROM names WHERE stop_name <> normalized ORDER BY stop_id LIMIT 3;

-- Остались ли после загрузки троллейбусы с кодом автобуса?
SELECT route_id, route_short_name, route_type, transport_type, count(*) OVER () AS affected
FROM routes WHERE route_type = 3 AND transport_type = 'trolley' ORDER BY route_id LIMIT 3;

--  Какие линии указаны у рейсов, хотя для них нет ни одной точки с координатами?
SELECT trips.shape_id, min(trips.trip_id) AS example_trip, count(*) AS trips
FROM trips
WHERE trips.shape_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM shapes WHERE shapes.shape_id = trips.shape_id AND shapes.shape_pt_lat IS NOT NULL AND shapes.shape_pt_lon IS NOT NULL)
GROUP BY trips.shape_id
ORDER BY trips.shape_id;
