use sea_orm_migration::prelude::*;

#[derive(DeriveMigrationName)]
pub struct Migration;

#[async_trait::async_trait]
impl MigrationTrait for Migration {
    async fn up(&self, manager: &SchemaManager) -> Result<(), DbErr> {
        manager
            .alter_table(
                Table::alter()
                    .table(ProductPromotion::Table)
                    .modify_column(
                        ColumnDef::new(ProductPromotion::PromotionId)
                            .string()
                            .not_null(),
                    )
                    .modify_column(ColumnDef::new(ProductPromotion::Description).text().null())
                    .modify_column(
                        ColumnDef::new(ProductPromotion::Value)
                            .decimal_len(19, 4)
                            .null(),
                    )
                    .modify_column(ColumnDef::new(ProductPromotion::BuyQty).integer().null())
                    .modify_column(ColumnDef::new(ProductPromotion::GetQty).integer().null())
                    .modify_column(ColumnDef::new(ProductPromotion::LandingUrl).string().null())
                    .to_owned(),
            )
            .await
    }

    async fn down(&self, manager: &SchemaManager) -> Result<(), DbErr> {
        manager
            .alter_table(
                Table::alter()
                    .table(ProductPromotion::Table)
                    .modify_column(
                        ColumnDef::new(ProductPromotion::PromotionId)
                            .uuid()
                            .not_null(),
                    )
                    .modify_column(
                        ColumnDef::new(ProductPromotion::Description)
                            .text()
                            .not_null(),
                    )
                    .modify_column(
                        ColumnDef::new(ProductPromotion::Value)
                            .decimal_len(19, 4)
                            .not_null(),
                    )
                    .modify_column(
                        ColumnDef::new(ProductPromotion::BuyQty)
                            .integer()
                            .not_null(),
                    )
                    .modify_column(
                        ColumnDef::new(ProductPromotion::GetQty)
                            .integer()
                            .not_null(),
                    )
                    .modify_column(
                        ColumnDef::new(ProductPromotion::LandingUrl)
                            .string()
                            .not_null(),
                    )
                    .to_owned(),
            )
            .await
    }
}

#[derive(DeriveIden)]
enum ProductPromotion {
    Table,
    PromotionId,
    Description,
    Value,
    BuyQty,
    GetQty,
    LandingUrl,
}
