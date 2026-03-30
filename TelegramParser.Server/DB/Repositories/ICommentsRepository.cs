using System.Linq.Expressions;

namespace TelegramParser.Server.DB.Repositories
{
    public interface ICommentsRepository<T> where T : class
    {
        Task AddAsync(T entity, CancellationToken ct = default);
        Task AddRangeAsync(IEnumerable<T> entities, CancellationToken ct = default);
        Task<IEnumerable<T>> GetAllAsync(CancellationToken ct = default);
        Task<IEnumerable<T>> FindAsync(Expression<Func<T, bool>> predicate, CancellationToken ct = default);
        Task<bool> AnyAsync(Expression<Func<T, bool>> predicate, CancellationToken ct = default);
        Task<T> GetByPostCommentAndChannelAsync(string channelUserName, int postId, int commentId, CancellationToken ct = default);
    }
}
