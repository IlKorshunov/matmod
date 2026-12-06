-- Сколько строк в каждой из восьми основных таблиц фида?
SELECT 'agency' AS table_name, count(*) AS rows FROM agency
UNION ALL SELECT 'routes', count(*) FROM routes
UNION ALL SELECT 'trips', count(*) FROM trips
UNION ALL SELECT 'stop_times', count(*) FROM stop_times
UNION ALL SELECT 'stops', count(*) FROM stops
UNION ALL SELECT 'calendar', count(*) FROM calendar
UNION ALL SELECT 'calendar_dates', count(*) FROM calendar_dates
UNION ALL SELECT 'frequencies', count(*) FROM frequencies;

-- Сколько маршрутов каждого вида после исправления кодов?
SELECT route_type, transport_type, count(*) AS routes
FROM routes
GROUP BY route_type, transport_type
ORDER BY route_type;

-- Сколько календарей использует каждое сочетание дней недели? 
SELECT week_mask, count(*) AS calendars
FROM calendar GROUP BY week_mask
ORDER BY calendars DESC, week_mask;

-- В каких рейсах одна и та же остановка встречается несколько раз?
SELECT trip_id, stop_id, array_agg(stop_sequence ORDER BY stop_sequence) AS positions, array_agg(departure_time ORDER BY stop_sequence) AS departures
FROM stop_times
GROUP BY trip_id, stop_id
HAVING count(*) > 1
ORDER BY trip_id, stop_id;

-- Анализ длительности интервалов движения.
SELECT min(headway_secs) AS min_seconds, percentile_disc(0.5) WITHIN GROUP (ORDER BY headway_secs) AS median_seconds, max(headway_secs) AS max_seconds
FROM frequencies;

-- Сколько маршрутов обслуживает остановку? Считаем разные route_id по всем рейсам фида.
WITH stop_coverage AS (
    SELECT stops.stop_id, count(DISTINCT trips.route_id) AS route_count
    FROM stops LEFT JOIN stop_times USING (stop_id) LEFT JOIN trips USING (trip_id)
    GROUP BY stops.stop_id
)
SELECT route_count, count(*) AS stops
FROM stop_coverage GROUP BY route_count ORDER BY route_count;

-- Сколько обычно длится рейс каждого вида транспорта от отправления с первой до прибытия на последнюю остановку?
SELECT transport_type, count(*) AS trips, percentile_disc(0.5) WITHIN GROUP (ORDER BY last_arrival - first_departure) AS median_duration
FROM routes JOIN trips USING (route_id) JOIN trip_summary USING (trip_id)
GROUP BY transport_type ORDER BY transport_type;

-- Как меняется плановый интервал по времени суток? Медиана по записям frequencies в каждом окне.
SELECT start_time, end_time, count(*) AS frequency_records, percentile_disc(0.5) WITHIN GROUP (ORDER BY headway_secs) AS median_headway_seconds
FROM frequencies
GROUP BY start_time, end_time ORDER BY start_time, end_time;

-- Для каких пар (route_id, direction_id) встречается несколько различных непустых shape_id?
SELECT route_id, route_short_name, transport_type, direction_id, array_agg(DISTINCT shape_id ORDER BY shape_id) AS shape_ids
FROM trips JOIN routes USING (route_id)
WHERE shape_id IS NOT NULL
GROUP BY route_id, route_short_name, transport_type, direction_id
HAVING count(DISTINCT shape_id) > 1
ORDER BY route_id, direction_id;

-- Одинаковые номера на табло.
SELECT route_short_name, array_agg(route_id ORDER BY route_id) AS route_ids, sum(count(*)) OVER () AS affected
FROM routes GROUP BY route_short_name HAVING count(*) > 1 ORDER BY route_short_name LIMIT 3;
