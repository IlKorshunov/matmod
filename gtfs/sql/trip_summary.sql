-- Одна строка на рейс: откуда и когда он выехал, число остановок, куда и когда приехал.
CREATE OR REPLACE VIEW lab.trip_summary AS
WITH trip_positions AS (
    SELECT trip_id,
           min(stop_sequence) AS first_position,
           max(stop_sequence) AS last_position,
           count(*) AS visits,
           sum(extract(epoch FROM departure_time)) AS sum_departure_sec
    FROM lab.stop_times
    GROUP BY trip_id
)
SELECT trip_positions.trip_id,
       first_visit.stop_id AS first_stop, last_visit.stop_id AS last_stop,
       first_visit.departure_time AS first_departure, last_visit.arrival_time AS last_arrival,
       trip_positions.visits, trip_positions.sum_departure_sec
FROM trip_positions
JOIN lab.stop_times AS first_visit
  ON first_visit.trip_id = trip_positions.trip_id
 AND first_visit.stop_sequence = trip_positions.first_position
JOIN lab.stop_times AS last_visit
  ON last_visit.trip_id = trip_positions.trip_id
 AND last_visit.stop_sequence = trip_positions.last_position;
