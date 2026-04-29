CREATE OR REPLACE PROCEDURE archive_old_orders AS
    v_cutoff DATE := ADD_MONTHS(SYSDATE, -24);
BEGIN
    INSERT INTO arch.archived_orders (
        order_id,
        customer_id,
        product_id,
        order_date,
        net_amount,
        status,
        archived_at
    )
    SELECT
        f.order_id,
        f.customer_key,
        f.product_key,
        f.order_date,
        f.net_amount,
        f.status,
        SYSDATE
    FROM dwh.fact.fact_sales f
    WHERE f.order_date < v_cutoff
      AND f.status IN ('COMPLETED', 'SHIPPED');

    DELETE FROM dwh.fact.fact_sales
    WHERE order_date < v_cutoff
      AND status IN ('COMPLETED', 'SHIPPED');

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END archive_old_orders;
/
