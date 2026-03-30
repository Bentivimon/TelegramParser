using Microsoft.EntityFrameworkCore;
using System.Linq.Expressions;
using TelegramParser.Server.DB.Entities;

namespace TelegramParser.Server.DB.Repositories
{
    public class CommentsRepository : ICommentsRepository<CommentEntity>
    {
        protected readonly AppDbContext _context;
        protected readonly DbSet<CommentEntity> _dbSet;

        public CommentsRepository(AppDbContext context)
        {
            _context = context;
            _dbSet = _context.Set<CommentEntity>();
        }

        public async Task AddAsync(CommentEntity entity, CancellationToken ct = default)
        {
            await _dbSet.AddAsync(entity, ct);
        }

        public async Task AddRangeAsync(IEnumerable<CommentEntity> entities, CancellationToken ct = default)
        {
            await _dbSet.AddRangeAsync(entities, ct);
        }

        public async Task<IEnumerable<CommentEntity>> GetAllAsync(CancellationToken ct = default)
        {
            return await _dbSet.ToListAsync(ct);
        }

        public async Task<IEnumerable<CommentEntity>> FindAsync(Expression<Func<CommentEntity, bool>> predicate, CancellationToken ct = default)
        {
            return await _dbSet.Where(predicate).ToListAsync(ct);
        }

        public async Task<bool> AnyAsync(Expression<Func<CommentEntity, bool>> predicate, CancellationToken ct = default)
        {
            return await _dbSet.AnyAsync(predicate, ct);
        }

        public async Task<CommentEntity> GetByPostCommentAndChannelAsync(string channelUserName, int postId, int commentId, CancellationToken ct = default)
        {
            return await _dbSet.FirstOrDefaultAsync(c => c.ChannelUserName == channelUserName && c.PostId == postId && c.CommentId == commentId, ct);
        }
    }
}
