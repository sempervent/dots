-- nvim-treesitter main (Neovim >= 0.12).
-- Parser installation happens in Lazy's build step, not on every startup.
-- Upstream build command is :TSUpdate. The install().wait() call is the
-- supported synchronous bootstrap for the languages DOTS highlights.

local languages = {
  "bash",
  "lua",
  "vim",
  "vimdoc",
  "markdown",
  "markdown_inline",
  "python",
  "javascript",
  "typescript",
  "json",
  "toml",
  "yaml",
  "go",
  "rust",
}

return {
  {
    "nvim-treesitter/nvim-treesitter",
    lazy = false,
    branch = "main",
    build = function()
      vim.cmd("TSUpdate")
      local ts = require("nvim-treesitter")
      ts.install(languages):wait(300000)
    end,
    config = function()
      require("nvim-treesitter").setup({})
      vim.api.nvim_create_autocmd("FileType", {
        group = vim.api.nvim_create_augroup("DotsTreesitter", { clear = true }),
        callback = function()
          pcall(vim.treesitter.start)
        end,
      })
    end,
  },
}
