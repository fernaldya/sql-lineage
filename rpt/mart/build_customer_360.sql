CREATE OR REPLACE PROCEDURE mart.build_customer_360 AS
BEGIN
    EXECUTE IMMEDIATE 'TRUNCATE TABLE mart.customer_360';

    INSERT INTO mart.customer_360 (
        customer_id,
        customer_name,
        email,
        region,
        continent,
        first_order_date,
        last_order_date,
        total_orders,
        total_quantity,
        total_gross_revenue,
        total_net_revenue,
        avg_order_value,
        favourite_category,
        favourite_channel
    )
    SELECT
        dc.customer_id,
        dc.customer_name,
        dc.email,
        dc.region,
        dc.continent,
        MIN(f.order_date)                        AS first_order_date,
        MAX(f.order_date)                        AS last_order_date,
        COUNT(DISTINCT f.order_id)               AS total_orders,
        SUM(f.quantity)                          AS total_quantity,
        SUM(f.gross_amount)                      AS total_gross_revenue,
        SUM(f.net_amount)                        AS total_net_revenue,
        ROUND(SUM(f.net_amount) / NULLIF(COUNT(DISTINCT f.order_id), 0), 2) AS avg_order_value,
        STATS_MODE(dp.category_name)             AS favourite_category,
        STATS_MODE(f.channel)                    AS favourite_channel
    FROM dwh.dim.dim_customer dc
    LEFT JOIN dwh.fact.fact_sales f ON dc.customer_id = f.customer_key
    LEFT JOIN dwh.dim.dim_product dp ON f.product_key = dp.product_id
    WHERE f.status NOT IN ('CANCELLED', 'RETURNED')
       OR f.status IS NULL
    GROUP BY
        dc.customer_id,
        dc.customer_name,
        dc.email,
        dc.region,
        dc.continent;

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END build_customer_360;
/
