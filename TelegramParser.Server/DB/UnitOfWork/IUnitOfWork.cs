using TelegramParser.Server.DB.Entities;
using TelegramParser.Server.DB.Repositories;

namespace TelegramParser.Server.DB.UnitOfWork
{
    public interface IUnitOfWork : IDisposable
    {
        ICommentsRepository<CommentEntity> Comments { get; }
        Task ExecuteUpdateSenderCrossCountryStatisticsAsync(CancellationToken ct = default);
        Task<List<TelegramParser.Server.DB.Entities.SenderCrossCountryStatisticEntity>> GetSenderCrossCountryStatisticsAsync(CancellationToken ct = default);
        Task<int> SaveChangesAsync(CancellationToken ct = default);
    }
}
