using System.Threading;
using System.Threading.Channels;
using System.Threading.Tasks;

namespace TelegramParser.Server.Services
{
    public interface IStatisticsUpdateQueue
    {
        ChannelReader<bool> Reader { get; }
        ValueTask QueueUpdateAsync(CancellationToken cancellationToken = default);
    }

    public class StatisticsUpdateQueue : IStatisticsUpdateQueue
    {
        private readonly Channel<bool> _queue = Channel.CreateUnbounded<bool>();

        public ChannelReader<bool> Reader => _queue.Reader;

        public ValueTask QueueUpdateAsync(CancellationToken cancellationToken = default)
        {
            return _queue.Writer.WriteAsync(true, cancellationToken);
        }
    }
}
