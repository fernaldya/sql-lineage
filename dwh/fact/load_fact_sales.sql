CREATE OR REPLACE PROCEDURE fact.load_fact_sales AS
    v_max_date DATE;
BEGIN
    SELECT NVL(MAX(order_date), DATE '2000-01-01')
    INTO v_max_date
    FROM fact.fact_sales;

    INSERT INTO fact.fact_sales (
        order_id,
        customer_key,
        product_key,
        order_date,
        ship_date,
        quantity,
        unit_price,
        discount_pct,
        gross_amount,
        net_amount,
        channel,
        status
    )
    SELECT
        o.order_id,
        dc.customer_id,
        dp.product_id,
        o.order_date,
        o.ship_date,
        o.quantity,
        o.unit_price,
        o.discount_pct,
        o.quantity * o.unit_price                                         AS gross_amount,
        o.quantity * o.unit_price * (1 - NVL(o.discount_pct, 0) / 100)  AS net_amount,
        o.channel,
        o.status
    FROM dsb.stg.stg_orders o
    JOIN dim.dim_customer dc ON o.customer_id = dc.customer_id
    JOIN dim.dim_product dp ON o.product_id = dp.product_id
    WHERE o.order_date > v_max_date
      AND o.status NOT IN ('CANCELLED', 'RETURNED')
      AND dc.customer_id IS NOT NULL
      AND dp.product_id IS NOT NULL;

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END load_fact_sales;
/
