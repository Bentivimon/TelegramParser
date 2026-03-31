using Microsoft.EntityFrameworkCore;
using TelegramParser.Server.DB.Entities;

namespace TelegramParser.Server.DB
{
    public class AppDbContext : DbContext
    {
        public AppDbContext(DbContextOptions<AppDbContext> options) : base(options) { }

        public DbSet<CommentEntity> Comments { get; set; }

        public DbSet<SenderCrossCountryStatisticEntity> SenderCrossCountryStatistics { get; set; }

        protected override void OnModelCreating(ModelBuilder modelBuilder)
        {
            base.OnModelCreating(modelBuilder);

            modelBuilder.Entity<CommentEntity>(entity =>
            {
                // Індекс по Country + SenderId
                entity.HasIndex(e => new { e.Country, e.SenderId })
                      .HasDatabaseName("idx_comments_country_sender");

                // Індекс по SenderId
                entity.HasIndex(e => e.SenderId)
                      .HasDatabaseName("idx_comments_sender");

                // Якщо потрібні вибірки по даті
                entity.HasIndex(e => e.CommentDate)
                      .HasDatabaseName("idx_comments_date");
            });

            modelBuilder.Entity<SenderCrossCountryStatisticEntity>(entity =>
            {
                entity.HasIndex(e => e.SenderId)
                      .IsUnique()
                      .HasDatabaseName("uq_sender");
            });

        }
    }
}

