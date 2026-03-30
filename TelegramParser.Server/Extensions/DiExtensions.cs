using Microsoft.AspNetCore.Builder;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using Microsoft.OpenApi.Models;
using System;
using System.IO;
using TelegramParser.Server.DB;
using TelegramParser.Server.DB.UnitOfWork;
using TelegramParser.Server.Services;

namespace TelegramParser.Server.Extensions
{
    public static class DiExtensions
    {
        public static WebApplicationBuilder AddApplicationServices(this WebApplicationBuilder builder)
        {
            var connectionString = builder.Configuration.GetConnectionString("DefaultConnection");
            if (string.IsNullOrWhiteSpace(connectionString))
                throw new InvalidOperationException("Connection string 'DefaultConnection' is missing from configuration.");

            builder.Services.AddSingleton<TelegramParser.Server.Services.Interfaces.ITelegramAuthService, TelegramParser.Server.Services.TelegramAuthService>();

            // Register EF Core DbContext for PostgreSQL
            builder.Services.AddDbContext<AppDbContext>(options => options.UseNpgsql(connectionString));

            // Register UnitOfWork
            builder.Services.AddScoped<IUnitOfWork, UnitOfWork>();

            // Add services to the container.
            builder.Services.AddControllers();

            // Authentication: API Key scheme
            builder.Services.AddAuthentication(options =>
            {
                options.DefaultAuthenticateScheme = "ApiKey";
                options.DefaultChallengeScheme = "ApiKey";
            })
                .AddScheme<Microsoft.AspNetCore.Authentication.AuthenticationSchemeOptions, TelegramParser.Server.Authentication.ApiKeyAuthenticationHandler>(
                    "ApiKey", options => { });

            builder.Services.AddAuthorization();
            builder.Services.AddScoped<TelegramParser.Server.Services.Interfaces.ITelegramManagementService, TelegramParser.Server.Services.TelegramManagementService>();

            // Background queue and hosted service for running statistics updates
            builder.Services.AddSingleton<IStatisticsUpdateQueue, StatisticsUpdateQueue>();
            builder.Services.AddHostedService<StatisticsUpdateHostedService>();

            // Swagger/OpenAPI
            builder.Services.AddEndpointsApiExplorer();
            builder.Services.AddSwaggerGen(c =>
            {
                c.AddSecurityDefinition("ApiKey", new OpenApiSecurityScheme
                {
                    Description = "API Key needed to access the endpoints. Add in header as 'X-API-KEY'.",
                    Name = "X-API-KEY",
                    In = ParameterLocation.Header,
                    Type = SecuritySchemeType.ApiKey,
                    Scheme = "ApiKeyScheme"
                });

                c.AddSecurityRequirement(new OpenApiSecurityRequirement
                {
                    {
                        new OpenApiSecurityScheme
                        {
                            Reference = new OpenApiReference { Type = ReferenceType.SecurityScheme, Id = "ApiKey" },
                            In = ParameterLocation.Header,
                            Name = "X-API-KEY",
                            Scheme = "ApiKeyScheme"
                        },
                        new string[] { }
                    }
                });
            });

            return builder;
        }

        public static WebApplication InitializeDatabase(this WebApplication app)
        {
            using (var scope = app.Services.CreateScope())
            {
                var services = scope.ServiceProvider;
                try
                {
                    var db = services.GetRequiredService<AppDbContext>();
                    db.Database.Migrate();

                    // Execute stored procedure creation script if present
                    try
                    {
                        var fileName = "UpdateSenderCrossCountryStatisticsProcedure.sql";
                        var candidatePaths = new[]
                        {
                            Path.Combine(Directory.GetCurrentDirectory(), "DB", "StoredProcedures", fileName),
                            Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "DB", "StoredProcedures", fileName)),
                            Path.Combine(AppContext.BaseDirectory, "DB", "StoredProcedures", fileName)
                        };

                        string procPath = null;
                        foreach (var p in candidatePaths)
                        {
                            if (File.Exists(p))
                            {
                                procPath = p;
                                break;
                            }
                        }

                        if (!string.IsNullOrEmpty(procPath))
                        {
                            var sql = File.ReadAllText(procPath);
                            if (!string.IsNullOrWhiteSpace(sql))
                            {
                                db.Database.ExecuteSqlRaw(sql);
                            }
                        }
                    }
                    catch (Exception ex)
                    {
                        var loggerFactory = services.GetService<ILoggerFactory>();
                        var logger = loggerFactory?.CreateLogger("DatabaseInit");
                        logger?.LogError(ex, "An error occurred while executing stored procedure script.");
                        // Do not rethrow - stored proc creation is optional at startup
                    }
                }
                catch (Exception ex)
                {
                    var loggerFactory = services.GetService<ILoggerFactory>();
                    var logger = loggerFactory?.CreateLogger("DatabaseInit");
                    logger?.LogError(ex, "An error occurred while migrating or initializing the database.");
                    // Rethrow so the app won't start in an invalid state
                    throw;
                }
            }

            return app;
        }

        public static WebApplication ConfigureSwaggerForDevelopment(this WebApplication app)
        {
            app.UseStaticFiles();
            app.UseSwagger();
            app.UseSwaggerUI(c =>
            {
                c.InjectJavascript("/swagger-auth.js");
            });

            return app;
        }
    }
}
