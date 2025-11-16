from datetime import datetime
import sys
from awsglue.context import GlueContext
from pyspark.conf import SparkConf
from awsglue.utils import getResolvedOptions
from awsglue.job import Job
from pyspark.context import SparkContext
from delta.tables import DeltaTable
from pyspark.sql.types import StringType, IntegerType, DoubleType, DateType
from pyspark.sql.functions import col, coalesce, lit, current_date

# ====== Parameters ======
args = getResolvedOptions(sys.argv, ['JOB_NAME'])

# ====== Spark Config ======
conf = (
    SparkConf()
    .set("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
    .set("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    # ป้องกัน dictionary encoding issues
    .set("spark.sql.parquet.enableVectorizedReader", "false")
)

sc = SparkContext(conf=conf)
glueContext = GlueContext(sc)
spark = glueContext.spark_session
job = Job(glueContext)
job.init(args['JOB_NAME'], args)

# ====== 1. อ่าน Delta Table (ทุก version ล่าสุด) ======
delta_path = "s3://<s3_name>/<delta_table>/"

try:
    # delta_table = DeltaTable.forPath(spark, delta_path)

    # # แสดง history
    # print("📜 Delta Table History (Latest 10):")
    # delta_table.history(10).select("version", "timestamp", "operation", "operationMetrics").show(truncate=False)

    # อ่านข้อมูลล่าสุดทั้งหมด (ไม่ระบุ version = อ่าน snapshot ล่าสุด)
    # df = spark.read.format("delta") \
    #     .option("parquet.enable.dictionary", "false") \
    #     .load(delta_path)
    df = spark.read.format("delta") \
        .option("mergeSchema", "true") \
        .load(delta_path) \
        .filter(col("ingest_date") == current_date())

    print(f"✅ Loaded {df.count()} rows from Delta table (latest snapshot)")

    # ตรวจสอบ ingest_date distribution
    print("📅 Ingest Date Distribution:")
    df.groupBy("ingest_date").count().orderBy(
        "ingest_date", ascending=False).show(20)

except Exception as e:
    print(f"❌ Error reading Delta table: {str(e)}")
    raise e

# ====== 2. Cast type ตาม PostgreSQL schema ======

df_transformed = df \
    .withColumn("product_id", coalesce(col("product_id").cast(StringType()), lit(""))) \
    .withColumn("product_name", coalesce(col("product_name").cast(StringType()), lit(""))) \
    .withColumn("catagory", coalesce(col("catagory").cast(StringType()), lit(""))) \
    .withColumn("supplier_id", coalesce(col("supplier_id").cast(StringType()), lit(""))) \
    .withColumn("supplier_name", coalesce(col("supplier_name").cast(StringType()), lit(""))) \
    .withColumn("stock_quantity", coalesce(col("stock_quantity").cast(IntegerType()), lit(0))) \
    .withColumn("reorder_level", coalesce(col("reorder_level").cast(IntegerType()), lit(0))) \
    .withColumn("reorder_quantity", coalesce(col("reorder_quantity").cast(IntegerType()), lit(0))) \
    .withColumn("unit_price", coalesce(col("unit_price").cast(DoubleType()), lit(0.0))) \
    .withColumn("date_received", coalesce(col("date_received").cast(DateType()), lit("1970-01-01").cast(DateType()))) \
    .withColumn("last_order_date", coalesce(col("last_order_date").cast(DateType()), lit("1970-01-01").cast(DateType()))) \
    .withColumn("expiration_date", coalesce(col("expiration_date").cast(DateType()), lit("1970-01-01").cast(DateType()))) \
    .withColumn("warehouse_location", coalesce(col("warehouse_location").cast(StringType()), lit(""))) \
    .withColumn("sales_volume", coalesce(col("sales_volume").cast(IntegerType()), lit(0))) \
    .withColumn("inventory_turnover_rate", coalesce(col("inventory_turnover_rate").cast(DoubleType()), lit(0.0))) \
    .withColumn("status", coalesce(col("status").cast(StringType()), lit(""))) \
    .withColumn("description", coalesce(col("description").cast(StringType()), lit(""))) \
    .withColumn("ingest_date", coalesce(col("ingest_date").cast(DateType()), lit("1970-01-01").cast(DateType())))  # ใช้จาก Delta Table

# ====== 3. ทำความสะอาดข้อมูล ======
df_transformed = df_transformed \
    .filter(col("product_id").isNotNull()) \
    .filter(col("product_id") != "") \
    .dropDuplicates(["product_id"])

# ====== 4. Repartition และ materialize ======
df_transformed = df_transformed.repartition(10)
df_transformed.cache()
record_count = df_transformed.count()
print(f"📦 Total records to write: {record_count}")

# ====== 5. แสดงข้อมูลตัวอย่าง ======
print("📋 Sample data:")
df_transformed.show(5, truncate=False)
df_transformed.printSchema()

# ====== 6. เขียนเข้า PostgreSQL (Upsert) ======
jdbc_url = "jdbc:postgresql://<rds_endpoint>:<port>/<db_name>"
user = "<user>"
password = "<password>"

try:
    # สร้าง temporary table ด้วย timestamp
    from datetime import datetime
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    temp_table = f"temp_product_catalog_{timestamp}"

    # 1. เขียนข้อมูลลง temp table
    print(f"📝 Writing to temporary table: {temp_table}")
    df_transformed.write \
        .format("jdbc") \
        .option("url", jdbc_url) \
        .option("dbtable", temp_table) \
        .option("user", user) \
        .option("password", password) \
        .option("driver", "org.postgresql.Driver") \
        .option("batchsize", 500) \
        .option("isolationLevel", "READ_UNCOMMITTED") \
        .mode("overwrite") \
        .save()

    # 2. ทำ Upsert จาก temp table ไป main table
    print("🔄 Performing UPSERT operation...")
    jdbc_conn = spark._jvm.java.sql.DriverManager.getConnection(
        jdbc_url, user, password)
    stmt = jdbc_conn.createStatement()

    upsert_query = f"""
    INSERT INTO product_catalog
    SELECT * FROM {temp_table}
    ON CONFLICT (product_id)
    DO UPDATE SET
        product_name = EXCLUDED.product_name,
        category = EXCLUDED.catagory,
        supplier_id = EXCLUDED.supplier_id,
        supplier_name = EXCLUDED.supplier_name,
        stock_quantity = EXCLUDED.stock_quantity,
        reorder_level = EXCLUDED.reorder_level,
        reorder_quantity = EXCLUDED.reorder_quantity,
        unit_price = EXCLUDED.unit_price,
        date_received = EXCLUDED.date_received,
        last_order_date = EXCLUDED.last_order_date,
        expiration_date = EXCLUDED.expiration_date,
        warehouse_location = EXCLUDED.warehouse_location,
        sales_volume = EXCLUDED.sales_volume,
        inventory_turnover_rate = EXCLUDED.inventory_turnover_rate,
        status = EXCLUDED.status,
        description = EXCLUDED.description,
        ingest_date = EXCLUDED.ingest_date  -- ใช้จาก Delta Table
    """

    stmt.execute(upsert_query)

    # 3. ลบ temp table
    print(f"🗑️ Dropping temporary table: {temp_table}")
    stmt.execute(f"DROP TABLE IF EXISTS {temp_table}")

    stmt.close()
    jdbc_conn.close()

    print(f"✅ Successfully upserted {record_count} records to PostgreSQL!")

except Exception as e:
    print(f"❌ Error writing to PostgreSQL: {str(e)}")
    print("💾 Saving debug output to S3...")
    df_transformed.write.mode("overwrite").parquet(
        "s3://<s3_name>/debug_output/")
    raise e
finally:
    df_transformed.unpersist()

job.commit()
