use sea_orm_migration::{prelude::*, schema::*};

#[derive(DeriveMigrationName)]
pub struct Migration;

#[async_trait::async_trait]
impl MigrationTrait for Migration {
    async fn up(&self, manager: &SchemaManager) -> Result<(), DbErr> {
        manager
            .create_table(
                Table::create()
                    .table(ProductCatalog::Table)
                    .if_not_exists()
                    .col(string(ProductCatalog::ProductId).primary_key())
                    .col(string(ProductCatalog::ProductName))
                    .col(string_null(ProductCatalog::Category))
                    .col(string(ProductCatalog::SupplierId))
                    .col(string(ProductCatalog::SupplierName))
                    .col(integer(ProductCatalog::StockQuantity))
                    .col(integer(ProductCatalog::ReorderLevel))
                    .col(integer(ProductCatalog::ReorderQuantity))
                    .col(decimal(ProductCatalog::UnitPrice))
                    .col(date(ProductCatalog::DateReceived))
                    .col(date(ProductCatalog::LastOrderDate))
                    .col(date(ProductCatalog::ExpirationDate))
                    .col(string(ProductCatalog::WarehouseLocation))
                    .col(integer(ProductCatalog::SalesVolume))
                    .col(decimal(ProductCatalog::InventoryTurnoverRate))
                    .col(string(ProductCatalog::Status))
                    .to_owned(),
            )
            .await?;
        manager
            .create_table(
                Table::create()
                    .table(ProductPromotion::Table)
                    .if_not_exists()
                    .col(uuid(ProductPromotion::PromotionId).primary_key())
                    .col(string(ProductPromotion::ProductId))
                    .col(string(ProductPromotion::Name))
                    .col(text_null(ProductPromotion::Description))
                    .col(string(ProductPromotion::PromoType))
                    .col(decimal_null(ProductPromotion::Value))
                    .col(integer_null(ProductPromotion::BuyQty))
                    .col(integer_null(ProductPromotion::GetQty))
                    .col(timestamp_with_time_zone(ProductPromotion::StartAt))
                    .col(timestamp_with_time_zone(ProductPromotion::EndAt))
                    .col(string_null(ProductPromotion::LandingUrl))
                    .col(boolean(ProductPromotion::IsActive).default(true))
                    .col(timestamp_with_time_zone(ProductPromotion::CreatedAt))
                    .foreign_key(
                        ForeignKeyCreateStatement::new()
                            .from(ProductPromotion::Table, ProductPromotion::ProductId)
                            .to(ProductCatalog::Table, ProductCatalog::ProductId)
                            .on_delete(ForeignKeyAction::Cascade),
                    )
                    .to_owned(),
            )
            .await
    }

    async fn down(&self, manager: &SchemaManager) -> Result<(), DbErr> {
        // Replace the sample below with your own migration scripts

        manager
            .drop_table(Table::drop().table(ProductCatalog::Table).to_owned())
            .await?;
        manager
            .drop_table(Table::drop().table(ProductPromotion::Table).to_owned())
            .await
    }
}

#[derive(DeriveIden)]
enum ProductCatalog {
    Table,
    ProductId,
    ProductName,
    Category,
    SupplierId,
    SupplierName,
    StockQuantity,
    ReorderLevel,
    ReorderQuantity,
    UnitPrice,
    DateReceived,
    LastOrderDate,
    ExpirationDate,
    WarehouseLocation,
    SalesVolume,
    InventoryTurnoverRate,
    Status,
}

#[derive(DeriveIden)]
enum ProductPromotion {
    Table,
    PromotionId,
    ProductId,
    Name,
    Description,
    PromoType,
    Value,
    BuyQty,
    GetQty,
    StartAt,
    EndAt,
    LandingUrl,
    IsActive,
    CreatedAt,
}
