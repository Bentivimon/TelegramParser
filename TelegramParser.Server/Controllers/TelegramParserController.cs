using Microsoft.AspNetCore.Mvc;
using TelegramParser.Server.Services.Interfaces;
using WTelegram;
using TelegramParser.Server.DB;
using Microsoft.EntityFrameworkCore;

namespace TelegramParser.Server.Controllers
{
    [ApiController]
    [Route("api/[controller]")]
    [Microsoft.AspNetCore.Authorization.Authorize]
    public class TelegramParserController(ITelegramManagementService telegramManagementService, ITelegramAuthService telegramAuthService) : ControllerBase
    {

        [HttpPost("start")]
        public async Task<IActionResult> StartLogin([FromBody] string phone)
        {
            object result = await telegramAuthService.LoginWithPhoneAsync(phone, CancellationToken.None); // надсилає код у Telegram
            return Ok(result);
        }

        [HttpPost("verify")]
        public async Task<IActionResult> VerifyCode([FromBody] string code, [FromQuery] string sessionId)
        {
            object result = await telegramAuthService.LoginWithCodeAsync(sessionId, code, CancellationToken.None); // перевіряє код
            return Ok(result);
        }

        [HttpPost("password")]
        public async Task<IActionResult> VerifyPassword([FromQuery] string sessionId, [FromBody] string password, CancellationToken ct)
        {
            object result = await telegramAuthService.LoginWithPasswordAsync(sessionId, password, ct);
            return Ok(result);
        }


        [HttpGet("comments/channel/{channelId}")]
        public async Task<IActionResult> GetCommentsForPostAsync(
            string channelId, [FromQuery] string sessionId, [FromQuery] int posts, [FromQuery] int comments, [FromQuery] string country)
        {
            string result = await telegramManagementService.GetCommentsAsync(sessionId, channelId, posts, comments, country, CancellationToken.None);

            return Ok(result);
        }

        [HttpGet("stats/senders")]
        public async Task<IActionResult> GetSenderCrossCountryStatistics()
        {
            var list = await telegramManagementService.GetSenderCrossCountryStatisticsAsync(CancellationToken.None);
            return Ok(list);
        }
    }
}
