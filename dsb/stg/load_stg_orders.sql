CREATE OR REPLACE PROCEDURE stg.load_stg_orders AS
    v_max_date DATE;
BEGIN
    SELECT NVL(MAX(order_date), DATE '2000-01-01')
    INTO v_max_date
    FROM stg.stg_orders;

    INSERT INTO stg.stg_orders (
        order_id,
        customer_id,
        product_id,
        quantity,
        unit_price,
        discount_pct,
        order_date,
        ship_date,
        status,
        channel
    )
    SELECT
        o.order_id,
        o.customer_id,
        ol.product_id,
        ol.qty,
        ol.unit_price,
        NVL(d.discount_pct, 0),
        o.order_date,
        o.ship_date,
        o.status,
        NVL(o.channel, 'ONLINE')
    FROM src.oms_orders o
    JOIN src.oms_order_lines ol ON o.order_id = ol.order_id
    LEFT JOIN src.oms_discounts d ON ol.discount_id = d.id
    WHERE o.order_date > v_max_date
      AND o.status != 'CANCELLED';

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END load_stg_orders;
/
