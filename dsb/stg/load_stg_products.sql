CREATE OR REPLACE PROCEDURE stg.load_stg_products AS
BEGIN
    MERGE INTO stg.stg_products tgt
    USING (
        SELECT
            p.product_id,
            p.sku,
            p.product_name,
            c.category_name,
            sc.subcategory_name,
            p.unit_cost,
            p.list_price,
            p.is_active,
            p.launch_date,
            p.updated_at
        FROM src.pim_products p
        JOIN src.pim_categories c ON p.category_id = c.id
        JOIN src.pim_subcategories sc ON p.subcategory_id = sc.id
        WHERE p.is_deleted = 0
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
            tgt.is_active        = src.is_active,
            tgt.updated_at       = src.updated_at
    WHEN NOT MATCHED THEN
        INSERT (product_id, sku, product_name, category_name, subcategory_name,
                unit_cost, list_price, is_active, launch_date, updated_at)
        VALUES (src.product_id, src.sku, src.product_name, src.category_name,
                src.subcategory_name, src.unit_cost, src.list_price, src.is_active,
                src.launch_date, src.updated_at);

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END load_stg_products;
/
