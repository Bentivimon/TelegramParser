using System;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using TelegramParser.Server.Services.Interfaces;

namespace TelegramParser.Server.Services
{
    public class StatisticsUpdateHostedService : BackgroundService
    {
        private readonly IStatisticsUpdateQueue _queue;
        private readonly IServiceProvider _serviceProvider;
        private readonly ILogger<StatisticsUpdateHostedService> _logger;

        public StatisticsUpdateHostedService(IStatisticsUpdateQueue queue, IServiceProvider serviceProvider, ILogger<StatisticsUpdateHostedService> logger)
        {
            _queue = queue ?? throw new ArgumentNullException(nameof(queue));
            _serviceProvider = serviceProvider ?? throw new ArgumentNullException(nameof(serviceProvider));
            _logger = logger ?? throw new ArgumentNullException(nameof(logger));
        }

        protected override async Task ExecuteAsync(CancellationToken stoppingToken)
        {
            _logger.LogInformation("StatisticsUpdateHostedService started.");

            var reader = _queue.Reader;

            try
            {
                while (await reader.WaitToReadAsync(stoppingToken))
                {
                    while (reader.TryRead(out var _))
                    {
                        try
                        {
                            using var scope = _serviceProvider.CreateScope();
                            var mgmt = scope.ServiceProvider.GetRequiredService<ITelegramManagementService>();
                            await mgmt.RunUpdateSenderCrossCountryStatisticsAsync(stoppingToken);
                        }
                        catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
                        {
                            // shutting down
                        }
                        catch (Exception ex)
                        {
                            _logger.LogError(ex, "Error while running UpdateSenderCrossCountryStatistics.");
                        }
                    }
                }
            }
            catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
            {
                // ignore
            }
            finally
            {
                _logger.LogInformation("StatisticsUpdateHostedService stopping.");
            }
        }
    }
}
