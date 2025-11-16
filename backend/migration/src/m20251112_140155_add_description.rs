use sea_orm_migration::prelude::*;

#[derive(DeriveMigrationName)]
pub struct Migration;

#[async_trait::async_trait]
impl MigrationTrait for Migration {
    async fn up(&self, manager: &SchemaManager) -> Result<(), DbErr> {
        // Replace the sample below with your own migration scripts

        manager
            .alter_table(
                Table::alter()
                    .table(ProductCatalog::Table)
                    .add_column(ColumnDef::new(ProductCatalog::Description).string().null())
                    .to_owned(),
            )
            .await
    }

    async fn down(&self, manager: &SchemaManager) -> Result<(), DbErr> {
        // Replace the sample below with your own migration scripts
        manager
            .alter_table(
                Table::alter()
                    .table(ProductCatalog::Table)
                    .drop_column(ProductCatalog::Description) // Specify the column to drop
                    .to_owned(),
            )
            .await
    }
}

#[derive(DeriveIden)]
enum ProductCatalog {
    Table,
    Description,
}
