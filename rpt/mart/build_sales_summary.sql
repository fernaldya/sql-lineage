CREATE OR REPLACE PROCEDURE mart.build_sales_summary AS
BEGIN
    EXECUTE IMMEDIATE 'TRUNCATE TABLE mart.sales_summary';

    INSERT INTO mart.sales_summary (
        report_date,
        region,
        category_name,
        channel,
        order_count,
        total_quantity,
        gross_revenue,
        net_revenue,
        avg_discount_pct,
        avg_margin_pct
    )
    SELECT
        TRUNC(f.order_date, 'MM')            AS report_date,
        dc.region,
        dp.category_name,
        f.channel,
        COUNT(DISTINCT f.order_id)           AS order_count,
        SUM(f.quantity)                      AS total_quantity,
        SUM(f.gross_amount)                  AS gross_revenue,
        SUM(f.net_amount)                    AS net_revenue,
        ROUND(AVG(f.discount_pct), 2)        AS avg_discount_pct,
        ROUND(AVG(dp.margin_pct), 2)         AS avg_margin_pct
    FROM dwh.fact.fact_sales f
    JOIN dwh.dim.dim_customer dc ON f.customer_key = dc.customer_id
    JOIN dwh.dim.dim_product dp ON f.product_key = dp.product_id
    WHERE f.order_date >= ADD_MONTHS(SYSDATE, -13)
      AND f.status = 'COMPLETED'
    GROUP BY
        TRUNC(f.order_date, 'MM'),
        dc.region,
        dp.category_name,
        f.channel;

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END build_sales_summary;
/
