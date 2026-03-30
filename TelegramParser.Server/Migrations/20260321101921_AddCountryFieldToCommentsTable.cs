using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace TelegramParser.Migrations
{
    /// <inheritdoc />
    public partial class AddCountryFieldToCommentsTable : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "Country",
                table: "Comments",
                type: "text",
                nullable: false,
                defaultValue: "UK");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "Country",
                table: "Comments");
        }
    }
}
