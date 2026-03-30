using Microsoft.EntityFrameworkCore;
using TelegramParser.Server.DB.Entities;
using TelegramParser.Server.DB.Repositories;

namespace TelegramParser.Server.DB.UnitOfWork
{
    public class UnitOfWork : IUnitOfWork
    {
        private readonly AppDbContext _context;
        private CommentsRepository _commentsRepo;

        public UnitOfWork(AppDbContext context)
        {
            _context = context;
        }

        public ICommentsRepository<CommentEntity> Comments => _commentsRepo ??= new CommentsRepository(_context);

        public async Task<int> SaveChangesAsync(CancellationToken ct = default)
        {
            return await _context.SaveChangesAsync(ct);
        }

        public async Task ExecuteUpdateSenderCrossCountryStatisticsAsync(CancellationToken ct = default)
        {
            const string sql = "SELECT update_sender_cross_country_statistics();";
            await _context.Database.ExecuteSqlRawAsync(sql, ct);
        }

        public async Task<List<SenderCrossCountryStatisticEntity>> GetSenderCrossCountryStatisticsAsync(CancellationToken ct = default)
        {
            return await _context.SenderCrossCountryStatistics.ToListAsync(ct);
        }

        public void Dispose()
        {
            _context.Dispose();
        }
    }
}
