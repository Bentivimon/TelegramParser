using System;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using TelegramParser.Server.Configurations;
using TelegramParser.Server.DB.Entities;
using TelegramParser.Server.DB.UnitOfWork;
using TelegramParser.Server.Models;
using TelegramParser.Server.Services.Interfaces;
using TL;
using WTelegram;

namespace TelegramParser.Server.Services
{
    public class TelegramManagementService : ITelegramManagementService
    {
        private readonly IUnitOfWork _unitOfWork;
        private readonly ITelegramAuthService _telegramAuthService;
        private readonly IStatisticsUpdateQueue _statisticsUpdateQueue;

        public TelegramManagementService(IUnitOfWork unitOfWork, ITelegramAuthService telegramAuthService, IStatisticsUpdateQueue statisticsUpdateQueue)
        {
            _unitOfWork = unitOfWork ?? throw new ArgumentNullException(nameof(unitOfWork));
            _telegramAuthService = telegramAuthService ?? throw new ArgumentNullException(nameof(telegramAuthService));
            _statisticsUpdateQueue = statisticsUpdateQueue ?? throw new ArgumentNullException(nameof(statisticsUpdateQueue));
        }

        public async Task RunUpdateSenderCrossCountryStatisticsAsync(CancellationToken ct = default)
        {
            await _unitOfWork.ExecuteUpdateSenderCrossCountryStatisticsAsync(ct);
        }

        public async Task<List<SenderCrossCountryStatisticDto>> GetSenderCrossCountryStatisticsAsync(CancellationToken ct = default)
        {
            var entities = await _unitOfWork.GetSenderCrossCountryStatisticsAsync(ct);
            var result = new List<SenderCrossCountryStatisticDto>(entities.Count);
            foreach (var e in entities)
            {
                result.Add(new SenderCrossCountryStatisticDto
                {
                    SenderId = e.SenderId,
                    UaCommentsCount = e.UaCommentsCount,
                    RuCommentsCount = e.RuCommentsCount
                });
            }

            return result;
        }

        public async Task<string> GetCommentsAsync(
            string sessionId, string channelUserName, int postsCount, int commentsCount, string country, CancellationToken ct)
        {
            TelegramClientModel? clientModel = _telegramAuthService.GetClientBySessionId(sessionId);

            if (clientModel == null)
            {
                return string.Empty;
            }
            // Отримати канал за username
            var resolved = await clientModel.Client.Contacts_ResolveUsername(channelUserName);
            var channel = resolved.Chat as Channel;

            // Отримати історію постів
            var posts = new List<Message>();
            int offsetId = 0;
            int totalFetched = 0;

            while (totalFetched < postsCount)
            {
                int batchSize = Math.Min(100, postsCount - totalFetched);

                var history = await clientModel.Client.Messages_GetHistory(channel, limit: batchSize, offset_id: offsetId);
                if (history?.Messages?.Count() == 0) break;

                foreach (var msgBase in history.Messages)
                {
                    if (msgBase is Message msg)
                    {
                        posts.Add(msg); // додаємо пост у колекцію
                        offsetId = msg.id;
                        totalFetched++;
                    }
                }

                await Task.Delay(500); // пауза для уникнення FLOOD_WAIT
            }

            // Collect entities (new private method)
            var entities = await CollectCommentEntitiesAsync(clientModel.Client, channel, posts, channelUserName, commentsCount, country, ct);

            // enqueue statistics update (background)
            _ = _statisticsUpdateQueue.QueueUpdateAsync(CancellationToken.None);

            // Build CSV output from saved entities
            return GenerateCsvFromEntities(entities);
        }

        private async Task<List<CommentEntity>> CollectCommentEntitiesAsync(
            Client client, Channel channel, IEnumerable<TL.MessageBase> messages, string channelUserName, int commentsCount, string country, CancellationToken ct)
        {
            var entities = new List<CommentEntity>();

            foreach (var msgBase in messages)
            {
                if (msgBase is Message msg)
                {
                    Console.WriteLine($"Post: {msg.message}");

                    // Перевірка наявності коментарів
                    if (msg.replies?.replies > 0)
                    {
                        int offsetId = 0;
                        while (true)
                        {
                            var replies = await client.Messages_GetReplies(channel, msg.id, limit: commentsCount, offset_id: offsetId);
                            if (replies?.Messages?.Length == 0) break;

                            foreach (var replyBase in replies.Messages)
                            {
                                if (replyBase is Message reply)
                                {
                                    offsetId = reply.id;
                                    DateTime commentDate;
                                    try
                                    {
                                        commentDate = reply.date;
                                    }
                                    catch
                                    {
                                        commentDate = DateTime.MinValue;
                                    }

                                    var commentText = reply.message ?? string.Empty;
                                    var commentFormatedText = string.IsNullOrEmpty(commentText) ? commentText : commentText.Replace("\r\n", " ").Replace("\n", " ").Replace("\r", " ");

                                    var existedComment = await _unitOfWork.Comments.GetByPostCommentAndChannelAsync(channelUserName, msg.id, reply.id, ct);
                                    if (existedComment == null)
                                    {
                                        var comment = new CommentEntity
                                        {
                                            ChannelUserName = channelUserName,
                                            PostId = msg.id,
                                            CommentId = reply.id,
                                            CommentDate = commentDate,
                                            CommentText = commentFormatedText,
                                            SenderId = reply.From?.ID ?? -1,
                                            Country = country
                                        };
                                        entities.Add(comment);

                                        await _unitOfWork.Comments.AddAsync(comment);
                                        continue;
                                    }

                                    entities.Add(existedComment);
                                }
                            }

                            // невелика пауза, щоб уникнути FLOOD_WAIT
                            await Task.Delay(500);
                        }
                    }
                }
            }

            await _unitOfWork.SaveChangesAsync(ct);
            return entities;
        }

        private static string GenerateCsvFromEntities(IEnumerable<CommentEntity> entities)
        {
            var sb = new System.Text.StringBuilder();
            sb.AppendLine("ChannelUserName,PostId,CommentId,CommentDate,CommentText,SenderId");

            static string EscapeCsv(string s)
            {
                if (s == null) return "";
                var escaped = s.Replace("\"", "\"\"");
                return "\"" + escaped + "\"";
            }

            foreach (var entity in entities)
            {
                var line = string.Join(",",
                    EscapeCsv(entity.ChannelUserName),
                    entity.PostId.ToString(),
                    entity.CommentId.ToString(),
                    EscapeCsv(entity.CommentDate == DateTime.MinValue ? string.Empty : entity.CommentDate.ToString("o")),
                    EscapeCsv(entity.CommentText ?? string.Empty),
                    entity.SenderId.ToString()
                );
                sb.AppendLine(line);
            }

            return sb.ToString();
        }
    }
}
