CREATE OR REPLACE PROCEDURE run_etl AS
BEGIN
    -- Stage raw data
    dsb.stg.load_stg_customer;
    dsb.stg.load_stg_orders;
    dsb.stg.load_stg_products;

    -- Load dimensions
    dim.load_dim_customer;
    dim.load_dim_product;

    -- Load facts
    fact.load_fact_sales;

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END run_etl;
/
