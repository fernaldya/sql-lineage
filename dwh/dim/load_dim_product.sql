CREATE OR REPLACE PROCEDURE dim.load_dim_product AS
BEGIN
    MERGE INTO dim.dim_product tgt
    USING (
        SELECT
            p.product_id,
            p.sku,
            p.product_name,
            p.category_name,
            p.subcategory_name,
            p.unit_cost,
            p.list_price,
            ROUND((p.list_price - p.unit_cost) / NULLIF(p.list_price, 0) * 100, 2) AS margin_pct,
            p.is_active,
            p.launch_date
        FROM dsb.stg.stg_products p
        WHERE p.is_active = 1
    ) src
    ON (tgt.product_id = src.product_id)
    WHEN MATCHED THEN
        UPDATE SET
            tgt.sku              = src.sku,
            tgt.product_name     = src.product_name,
            tgt.category_name    = src.category_name,
            tgt.subcategory_name = src.subcategory_name,
            tgt.unit_cost        = src.unit_cost,
            tgt.list_price       = src.list_price,
            tgt.margin_pct       = src.margin_pct,
            tgt.is_active        = src.is_active
    WHEN NOT MATCHED THEN
        INSERT (product_id, sku, product_name, category_name, subcategory_name,
                unit_cost, list_price, margin_pct, is_active, launch_date)
        VALUES (src.product_id, src.sku, src.product_name, src.category_name,
                src.subcategory_name, src.unit_cost, src.list_price, src.margin_pct,
                src.is_active, src.launch_date);

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END load_dim_product;
/
