using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace TelegramParser.Migrations
{
    /// <inheritdoc />
    public partial class AddUniqueForSenderIdInStatisticsTable : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateIndex(
                name: "uq_sender",
                table: "SenderCrossCountryStatistics",
                column: "SenderId",
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropIndex(
                name: "uq_sender",
                table: "SenderCrossCountryStatistics");
        }
    }
}
