using System.Threading;
using System.Threading.Tasks;

namespace TelegramParser.Server.Services.Interfaces
{
    public interface ITelegramManagementService
    {
        Task<string> GetCommentsAsync(string sessionId, string channelUserName, int postsCount, int commentsCount, string country, CancellationToken ct);
        Task RunUpdateSenderCrossCountryStatisticsAsync(CancellationToken ct = default);
        Task<List<TelegramParser.Server.Models.SenderCrossCountryStatisticDto>> GetSenderCrossCountryStatisticsAsync(CancellationToken ct = default);
    }
}
