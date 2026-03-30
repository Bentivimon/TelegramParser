using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace TelegramParser.Migrations
{
    /// <inheritdoc />
    public partial class Addndexes : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateIndex(
                name: "idx_comments_country_sender",
                table: "Comments",
                columns: new[] { "Country", "SenderId" });

            migrationBuilder.CreateIndex(
                name: "idx_comments_date",
                table: "Comments",
                column: "CommentDate");

            migrationBuilder.CreateIndex(
                name: "idx_comments_sender",
                table: "Comments",
                column: "SenderId");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropIndex(
                name: "idx_comments_country_sender",
                table: "Comments");

            migrationBuilder.DropIndex(
                name: "idx_comments_date",
                table: "Comments");

            migrationBuilder.DropIndex(
                name: "idx_comments_sender",
                table: "Comments");
        }
    }
}
